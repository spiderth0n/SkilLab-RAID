# SkilLab-RAID

> **V2 documentation** for branch `SkilLab-RAID-V2`. Stable core is `main`; V2 changes reach it only through pull requests. See [SkilLab branches](https://github.com/spiderth0n/SkilLab/blob/SkilLabV2/docs/BRANCHES.md) and [installation on every OS](https://github.com/spiderth0n/SkilLab/blob/SkilLabV2/docs/INSTALL.md).

I built RAID for people who have never used an AI. It asks them about twenty short questions about how they already work, on paper or on a screen, and turns the answers into a starting profile that the rest of SkilLab can use. They never have to know what a prompt is.

**Status: V2, on the branch `SkilLab-RAID-V2`.** Stable `main` contains the earlier RAID implementation, including Resume Decryptor.

## Try it

I kept RAID free of dependencies, but it needs the style-twin code from [root SkilLab](https://github.com/spiderth0n/SkilLab/tree/SkilLabV2), because I didn't want a second copy of the modulator. The simplest way is to clone root with its parts:

~~~bash
git clone -b SkilLabV2 --recurse-submodules https://github.com/spiderth0n/SkilLab.git
cd SkilLab
pip install -e raid
skillab-raid talk
~~~

If RAID is somewhere else, set `SKILLAB_ROOT` to the root checkout.

A piece of a real run:

~~~text
Thanks. If a stranger read something you wrote for yourself, which words would they need explained?
> I use GRN when the goods came in, and BO for a back order.

That helps. You said "I use GRN when the goods came in". When there is a choice to make in that, what do you look at first?
> I keep short notes in my ledger, one line for each job.

That helps. You mentioned "ledger". If you leave a note for yourself there, what goes in it?
~~~

## Where it sits

~~~text
Ved (voice) -> RAID -> style-twin modulator -> Router -> Firebox VM
~~~

| Part | What it does here |
|---|---|
| Ved | Says one line, passes the answer back. It gets `session_id`, `say` and `done`, and nothing else |
| RAID | Chooses the next question, tracks confidence, tells Ved when to stop |
| Modulator | Turns the signals into the style profile and proficiency vector, with its own scoring |
| Router | Shows the profile for review, and keeps it until the person has looked at it |
| Firebox | Gets the reviewed profile at `/firebox/profile/style-profile.json` before the skill's own files |

I kept the checklist away from Ved so the voice can't read it out or lead the person towards an answer.

## How the interview works

1. **Style.** Shorthand, private notes, ways of marking things up, how they explain and ask. Usually 8 or 9 answers.
2. **Skills.** What they do all day, how they check it, what they do when it goes wrong. Usually 8.
3. **Merge.** One or two questions that tie the two together, or that settle two answers that disagree.

There is a checklist of 28 topics, but no list of questions. Each question is put together when it is needed, from the topic that would teach RAID the most, the wordings it hasn't used, and words from the person's own answers. Two sessions don't get the same interview.

It stops when confidence passes 0.80. In my scripted runs a talkative person was done after 17 to 20 answers, mixed answers took 23 to 27, and very thin answers ran to the cap of 30. Change it with `--threshold` and `--max-questions` (30 is the most).

**RAID's confidence is my own heuristic, not the official proficiency score.** It only decides whether to ask another question. The proficiency vector comes from the modulator, whose scoring I left alone. That scoring looks for coding habits, so a shop owner scores 0 for architecture today. I'd rather show that than hide it.

## No invented facts

A question like "how do you use Excel for that?" is wrong if nobody mentioned Excel. So:

- every question stores its topic, and for each quoted word, the answer it came from;
- a word is only quoted if the person said it about themselves. "I don't use Excel" and "my sister uses QuickBooks" don't count;
- each question and the final profile go through [Hallucination Fix](https://github.com/spiderth0n/SkilLab-SKILLS/tree/SkilLab-SKILLS-V2/skills/sentinel/meta/hallucination-fix). An invented question is replaced by the plain one, and an invented trait or keyword is quarantined;
- `tests/test_no_invented_facts.py` fails if any of this stops being true.

The traits come from fixed word rules, so they can miss a meaning. That is why the person reviews the profile before anything uses it.

## Ways to use it

| Door | How |
|---|---|
| Command line | `skillab-raid talk`, `skillab-raid resume FILE --authorized` |
| Ved | `skillab-raid serve`, then `ved interview` (`--voice` to speak) |
| HTTP | `skillab-raid serve`, then `POST /v1/interviews` and `POST /v1/interviews/{id}/answers` |
| MCP | `skillab-raid mcp`: `raid_start`, `raid_answer`, `raid_status`, `raid_seed`, `raid_forget`, `raid_check`, `raid_resume_decryptor` |
| Python | `from skillab_raid import Interview, decrypt_resume` |

~~~python
from skillab_raid import Interview

iv = Interview()
print(iv.start()["say"])
while not iv.done:
    print(iv.answer(input("> "))["say"])
seed = iv.seed()
~~~

`skillab-raid talk --router-url http://127.0.0.1:8788` loads the result into a running Router. The HTTP server listens on this machine only; for any other address I made `SKILLAB_RAID_KEY` required.

It needs no model. `--model ollama:qwen2.5:1.5b` lets one reword the questions through the Router's providers, and a rewrite that adds a single new word is thrown away.

## Resume Decryptor

Resume Decryptor turns a resume (text, PDF or DOCX) into a style-twin seed profile. It reads the resume and only the public profile links written on it: no logins, nothing behind a wall, no other links, and it follows robots.txt. Before it reads anything, the requester confirms once that they are authorized to process the resume. Every trait names where it came from, a resume line or a listed link. The seed is the existing modulator's own output, with the placeholder proficiency scorer unchanged.

~~~bash
skillab-raid resume jordan.pdf --authorized            # prints the profile and the next options
skillab-raid resume jordan.docx --authorized --offline --out seed.json
~~~

~~~python
from skillab_raid import decrypt_resume

result = decrypt_resume("jordan.txt", authorized=True, fetch=False)
seed = result["seed"]
~~~

Over HTTP it is `POST /v1/resume-decryptor` with `{"authorized": true, "text": "..."}`, and over MCP it is the tool `raid_resume_decryptor`. Without the confirmation, every door asks for it and reads nothing.

## In the person's own language

With [SkilLab-Lingo](https://github.com/spiderth0n/SkilLab-Lingo/tree/SkilLab-Lingo-V2) installed or checked out next to RAID, the interview can run in Hindi, Spanish, Tamil, Arabic or Bengali, and in Hinglish when you name that language.
`skillab-raid talk --language Hindi`, `"language": "Hindi"` over HTTP or `language` over MCP picks one.
With `SKILLAB_LANGUAGE_ENGINE=on` it follows the language of the first answer instead, but it does not switch automatically to Hinglish, which goes through Polyglot.
RAID uses Lingo's interview lines, which currently cover those languages; Lingo's newer Gujarati and Marathi packs do not add RAID interview lines. The questions are written in that language, and RAID reads the answers as they are, so nothing goes through English. Without Lingo, or with the setting off, nothing changes.

The lines and word lists are Lingo's; RAID only has the hook, in `native.py`.

## What is kept

RAID asks before the first question, and a no ends it. The answers stay in memory and are never written to disk. Passwords and keys are blanked out before anything reads them. Emails, phone numbers and card numbers become placeholders such as `[EMAIL_1]` at the same moment, and no question ever quotes one. PII Scrubber does that, from SkilLab-Router or from the skill in `skills/`. If RAID finds neither, the interview still runs and its status says `personal_data_checked: false`. What is saved is the style labels, the person's own keywords and the scores, under `~/.skillab/styletwin`. `python -m styletwin revoke raid-interview`, run from root SkilLab, deletes it.

## What I haven't tested

- A real person. The tests use a scripted shop owner and random answers.
- Ved's microphone and speaker. The chain test uses Ved's real interview code with typed text.
- A real VM. The chain test uses Firebox's fake backend, which writes to a folder, because the machine I built this on has no KVM.
- A native speaker. I wrote the lines in the other languages, and nobody who grew up with one has checked them.
- Rewording with `--model` in another language. It stays off there.

## Tests

~~~bash
pip install -e ".[dev]"
pytest
~~~

The full-chain test also needs SkilLab-Router and SkilLab-Firebox installed and a SkilLab-Ved checkout, and is skipped without them. CI runs it on the V1, V2 and main branches.

## Licence

MIT, see [LICENSE](LICENSE).
