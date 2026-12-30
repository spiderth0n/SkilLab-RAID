"""Resume Decryptor: a resume (text, PDF or DOCX) becomes a style-twin seed profile for one person.

What it reads: the resume itself, and only the public profile links written on that resume. No logins, no pages behind a
wall, no search and no links that the listed pages point to. Every trait and every signal carries where it came from: a
resume line ("resume line 4") or a listed link ("link https://...").

Consent: the requester confirms once that they are authorized to process this resume. Nothing is read before that.
The person on the resume is never asked for consent.

The seed is the modulator's own output (styletwin.modulator.modulate), found through RAID's bridge. RAID's seed.deliver
loads it into the Router. The proficiency vector comes from the existing placeholder scorer, unchanged.
"""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import html
import io
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .bridge import styletwin
from .seed import deliver

__all__ = ["decrypt", "read_resume", "listed_links", "render", "ASK"]

SOURCE = "resume-decryptor"
USER_AGENT = "SkilLab-Resume-Decryptor"
MAX_BYTES = 5_000_000
MAX_LINKS = 5
ASK = "Before I read this resume, please confirm that you are authorized to process it."
NEXT_DONE = ["Review the seed in the Router: skillab-router style-twin load --profile FILE", "Show where each trait came from",
             "Add a link's page text if it was skipped", "Decrypt another resume"]
NEXT_ASK = ["Confirm you are authorized to process this resume", "Show what Resume Decryptor reads", "Stop here"]

_URL = re.compile(r"(?:https?://)?(?:www\.)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s,;|)\]]*)?", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NOT_A_LINK = re.compile(r"\.(?:py|js|ts|md|txt|pdf|docx|json|yaml|yml|csv|png|jpg)$|^(?:node|react|vue|next|asp)\.js$", re.I)
_FILE_TLD_OK = ("com", "org", "net", "io", "dev", "me", "in", "co", "ai", "app", "page", "site", "info", "edu", "xyz")

SKILLS = (
    "Python", "Java", "JavaScript", "TypeScript", "C++", "C#", "Go", "Rust", "Ruby", "PHP", "Swift", "Kotlin", "Scala", "R",
    "SQL", "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Excel", "Tableau", "Power BI", "Pandas", "NumPy",
    "TensorFlow", "PyTorch", "scikit-learn", "Machine Learning", "Data Analysis", "Statistics", "React", "Angular", "Vue",
    "Node.js", "Django", "Flask", "FastAPI", "Spring", "HTML", "CSS", "Docker", "Kubernetes", "AWS", "Azure", "GCP",
    "Terraform", "Linux", "Git", "CI/CD", "Airflow", "Spark", "Kafka", "Figma", "Photoshop", "Agile", "Scrum", "Jira",
    "Project Management", "Communication", "Leadership", "Testing", "Selenium", "Pytest",
)
_ROLE = re.compile(r"\b(engineer|developer|analyst|manager|designer|scientist|architect|consultant|lead|intern|tester|"
                   r"specialist|director|administrator|writer|researcher|officer|coordinator)\b", re.I)
_YEARS = re.compile(r"\b(19|20)\d{2}\b")
_PAST = re.compile(r"^(built|wrote|led|managed|designed|developed|created|fixed|improved|reduced|increased|delivered|"
                   r"maintained|tested|launched|automated|analy[sz]ed|migrated|implemented|optimi[sz]ed|trained|ran|set)\b", re.I)
_BULLET = re.compile(r"^\s*[-*\u2022\u2023\u25aa\u00b7]\s*")


# ------------------------------------------------------------------------------------------------------ reading files
def _pdf_text(data: bytes) -> str:
    """Text of a simple PDF, standard library only. Handles FlateDecode streams and literal or hex strings."""
    out: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = m.group(1)
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            pass
        if b"Tj" not in raw and b"TJ" not in raw:
            continue
        for line in re.split(rb"(?:T\*|Td|TD|ET)\b", raw):
            parts = []
            for s in re.finditer(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]+>", line):
                tok = s.group(0)
                if tok.startswith(b"("):
                    body = re.sub(rb"\\([0-7]{1,3})", lambda o: bytes([int(o.group(1), 8)]), tok[1:-1])
                    body = re.sub(rb"\\(.)", rb"\1", body, flags=re.S)
                    parts.append(body.decode("latin-1"))
                else:
                    h = re.sub(rb"\s", b"", tok[1:-1])
                    try:
                        b = bytes.fromhex(h.decode() + ("0" if len(h) % 2 else ""))
                        parts.append(b.decode("utf-16-be") if b.startswith(b"\xfe\xff") else b.decode("latin-1"))
                    except ValueError:
                        pass
            if parts:
                out.append("".join(parts))
    return "\n".join(out)


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
        links = []
        try:
            rels = z.read("word/_rels/document.xml.rels").decode("utf-8", "replace")
            links = [html.unescape(u) for u in re.findall(r'Target="([^"]+)"[^>]*TargetMode="External"', rels)]
            links += [html.unescape(u) for u in re.findall(r'TargetMode="External"[^>]*Target="([^"]+)"', rels)]
        except KeyError:
            pass
    xml = re.sub(r"<w:tab/>", " ", xml)
    xml = re.sub(r"</w:p>", "\n", xml)
    text = html.unescape(re.sub(r"<[^>]+>", "", xml))
    missing = [u for u in dict.fromkeys(links) if u not in text and u.startswith("http")]
    return text + ("\n" + "\n".join(missing) if missing else "")


def read_resume(resume: str | Path | bytes, filename: str = "") -> tuple[str, str]:
    """(text, kind). resume is a path, the resume text itself, or bytes. PDF and DOCX are read with the standard library."""
    data: bytes | None = None
    name = filename.lower()
    if isinstance(resume, bytes):
        data = resume
    elif isinstance(resume, Path) or (isinstance(resume, str) and "\n" not in resume and len(resume) < 1024 and Path(resume).is_file()):
        p = Path(resume)
        data, name = p.read_bytes(), p.name.lower()
    if data is None:
        return str(resume), "text"
    if data[:4] == b"%PDF" or name.endswith(".pdf"):
        text = _pdf_text(data)
        if not text.strip():
            raise ValueError("this PDF has no readable text (a scanned image?). Paste the resume text instead.")
        return text, "pdf"
    if data[:2] == b"PK" or name.endswith(".docx"):
        return _docx_text(data), "docx"
    return data.decode("utf-8", "replace"), "text"


# ------------------------------------------------------------------------------------------------------ listed links
def listed_links(lines: list[str]) -> list[dict[str, Any]]:
    """Public profile links written on the resume, in order, each with its resume line. Emails are not links."""
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, line in enumerate(lines, 1):
        clean = _EMAIL.sub(" ", line)
        for m in _URL.finditer(clean):
            raw = m.group(0).rstrip(".")
            host = re.sub(r"^(?:https?://)?(?:www\.)?", "", raw, flags=re.I).split("/")[0].lower()
            if _NOT_A_LINK.search(raw) or host.rsplit(".", 1)[-1] not in _FILE_TLD_OK:
                continue
            if "." not in host or (("/" not in raw.rstrip("/").split(host, 1)[-1]) and not re.search(
                    r"github|gitlab|linkedin|behance|dribbble|medium|kaggle|stackoverflow", host)):
                if "/" not in raw.split(host, 1)[-1] and host.count(".") > 2:
                    continue
            url = raw if raw.lower().startswith("http") else "https://" + raw
            key = url.lower().rstrip("/")
            if key not in seen:
                seen.add(key)
                found.append({"url": url, "line": n})
    return found


def _public(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return False
    return True


_WALL = re.compile(r"(sign in|log in|login|join now|create account|authwall|captcha|verify you are human)", re.I)


def robots_allows(url: str, timeout: float = 10.0) -> bool:
    """Whether the site's robots.txt lets this reader fetch the page. A missing robots.txt allows it; one that cannot be
    read (a server error) counts as a refusal."""
    parts = urllib.parse.urlparse(url)
    robots = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        req = urllib.request.Request(robots, headers={"User-Agent": USER_AGENT})
        with _opener().open(req, timeout=timeout) as r:
            lines = r.read(500_000).decode("utf-8", "replace").splitlines()
    except urllib.error.HTTPError as exc:
        return exc.code < 500  # RFC 9309: unavailable means allowed
    except (urllib.error.URLError, OSError, ValueError):
        return False
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(lines)
    return rp.can_fetch(USER_AGENT, url)


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to another public web address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        target = urllib.parse.urlparse(newurl)
        if target.scheme not in ("http", "https") or not _public(target.hostname or ""):
            raise urllib.error.URLError("redirected to an address that is not public")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_PublicRedirects)


def fetch_public(url: str, timeout: float = 10.0) -> dict[str, Any]:
    """GET one listed link with no cookies and no credentials, if robots.txt allows it. Reports a wall instead of trying
    to get past it."""
    host = urllib.parse.urlparse(url).hostname or ""
    if not url.lower().startswith(("http://", "https://")) or not _public(host):
        return {"status": "skipped", "why": "not a public web address"}
    if not robots_allows(url, timeout):
        return {"status": "skipped", "why": "the site's robots.txt does not allow it"}
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with _opener().open(req, timeout=timeout) as r:
            body = r.read(MAX_BYTES).decode("utf-8", "replace")
            final = r.geturl()
    except urllib.error.HTTPError as exc:
        return {"status": "skipped", "why": f"the page answered {exc.code}" + (" (login wall)" if exc.code in (401, 403, 999) else "")}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"status": "skipped", "why": f"could not read the page: {getattr(exc, 'reason', exc)}"}
    if urllib.parse.urlparse(final).hostname != host and re.search(r"login|signin|auth", final, re.I):
        return {"status": "skipped", "why": "redirected to a login page"}
    text = _page_text(body)
    if len(text.split()) < 40 and _WALL.search(text):
        return {"status": "skipped", "why": "the page asks for a login"}
    return {"status": "read", "text": text}


def _page_text(body: str) -> str:
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()


# ------------------------------------------------------------------------------------------------------ persona
def _skills_in(text: str) -> list[str]:
    out = []
    for s in SKILLS:
        if re.search(r"(?<![\w+#])" + re.escape(s) + r"(?![\w+#])", text, re.I):
            out.append(s)
    return out


def _prov(kind: str, ref: str, line: str) -> dict[str, Any]:
    return {"source": kind, "ref": ref, "quote": line.strip()[:160]}


def persona(lines: list[str], pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Skills, experience patterns, communication style and career trajectory, each traced to its source."""
    skills: dict[str, dict[str, Any]] = {}
    roles: list[dict[str, Any]] = []
    bullets: list[tuple[int, str]] = []
    for n, line in enumerate(lines, 1):
        for s in _skills_in(line):
            skills.setdefault(s.lower(), {"skill": s, "provenance": _prov("resume", f"resume line {n}", line)})
        plain = _BULLET.sub("", line).strip()
        if _BULLET.match(line) and plain:
            bullets.append((n, plain))
        if _ROLE.search(plain) and (_YEARS.search(plain) or not _BULLET.match(line)) and len(plain.split()) <= 14 and not plain.endswith("."):
            roles.append({"role": plain, "year": int(_YEARS.search(plain).group(0)) if _YEARS.search(plain) else None,
                          "provenance": _prov("resume", f"resume line {n}", line)})
    for page in pages:
        if page["status"] == "read":
            for s in _skills_in(page["text"]):
                skills.setdefault(s.lower(), {"skill": s, "provenance": _prov("link", f"link {page['url']}", page["text"][:160])})

    verbs = [b.split()[0].lower() for _, b in bullets if b.split()]
    patterns = []
    if verbs:
        top = max(sorted(set(verbs)), key=verbs.count)
        n = next(n for n, b in bullets if b.split()[0].lower() == top)
        patterns.append({"pattern": f"starts achievement lines with '{top}' ({verbs.count(top)} of {len(verbs)})",
                         "provenance": _prov("resume", f"resume line {n}", next(b for m, b in bullets if m == n))})
    numbers = [(n, b) for n, b in bullets if re.search(r"\d", b)]
    if numbers:
        patterns.append({"pattern": f"gives numbers in {len(numbers)} of {len(bullets)} achievement lines",
                         "provenance": _prov("resume", f"resume line {numbers[0][0]}", numbers[0][1])})
    tested = [(n, b) for n, b in bullets if re.search(r"\btests?\b|testing", b, re.I)]
    if tested:
        patterns.append({"pattern": "mentions tests in the work", "provenance": _prov("resume", f"resume line {tested[0][0]}", tested[0][1])})

    style = []
    prose = [(n, _BULLET.sub("", line).strip()) for n, line in enumerate(lines, 1) if _BULLET.sub("", line).strip()]
    if prose:
        avg = sum(len(p.split()) for _, p in prose) / len(prose)
        length = "short lines" if avg <= 12 else "medium lines" if avg <= 25 else "long lines"
        style.append({"trait": length, "provenance": _prov("resume", f"resume line {prose[0][0]}", prose[0][1])})
    plain = next(((n, p) for n, p in prose if re.search(r"\bplain|concise|brief|short\b", p, re.I)), None)
    if plain:
        style.append({"trait": "plain, short wording", "provenance": _prov("resume", f"resume line {plain[0]}", plain[1])})
    first = next(((n, p) for n, p in prose if re.search(r"\b(I|my|me)\b", p)), None)
    style.append({"trait": "first person" if first else "no first person, as resumes usually are",
                  "provenance": _prov("resume", f"resume line {first[0] if first else (prose[0][0] if prose else 1)}",
                                      first[1] if first else (prose[0][1] if prose else ""))})

    ordered = sorted(roles, key=lambda r: (r["year"] is None, r["year"] or 0))
    trajectory: dict[str, Any] = {"roles": ordered}
    if len(ordered) >= 2:
        a, b = ordered[0]["role"], ordered[-1]["role"]
        trajectory["path"] = f"from '{a}' to '{b}'"
    elif ordered:
        trajectory["path"] = f"one role listed: '{ordered[0]['role']}'"
    else:
        trajectory["path"] = "no roles with a title found"
    return {"name": _person_name(lines), "skills": list(skills.values()), "experience_patterns": patterns,
            "communication_style": style, "career_trajectory": trajectory}


def _signals(lines: list[str], p: dict[str, Any], auth_id: str) -> list[dict[str, Any]]:
    """Style signals in the modulator's own kinds, each with provenance (source_id, item_ref = resume line or link)."""
    cap = styletwin().capture
    now = _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    out = []

    def add(kind: str, value: str, prov: dict[str, Any], weight: float = 0.8) -> None:
        out.append(cap.StyleSignal(kind=kind, value=value, weight=weight,
                                   provenance=cap.Provenance(SOURCE, prov["ref"], auth_id, now)).to_dict())

    for t in p["communication_style"]:
        if t["trait"] in ("short lines", "medium lines", "long lines"):
            add("formatting", t["trait"].replace(" ", "-"), t["provenance"])
        elif t["trait"] == "plain, short wording":
            add("comments", "plain-short-wording", t["provenance"])
    bullets = [(n, _BULLET.sub("", line).strip()) for n, line in enumerate(lines, 1) if _BULLET.match(line)]
    past = [(n, b) for n, b in bullets if _PAST.match(b)]
    if past:
        add("commit_voice", "past-tense-action-verbs", _prov("resume", f"resume line {past[0][0]}", past[0][1]))
    tests = [(n, b) for n, b in bullets if re.search(r"\btests?\b|testing", b, re.I)]
    if tests:
        add("test_style", "tests-mentioned", _prov("resume", f"resume line {tests[0][0]}", tests[0][1]))
    heads = [(n, line) for n, line in enumerate(lines, 1) if re.match(r"^\s*(skills|experience|education|projects)\b", line, re.I)]
    if len(heads) >= 2:
        add("prompting", "structured-with-constraints", _prov("resume", f"resume line {heads[0][0]}", heads[0][1]), 0.6)
    return out


# ------------------------------------------------------------------------------------------------------ the seed
def decrypt(resume: str | Path | bytes, *, authorized: bool = False, fetch: bool = True, filename: str = "",
            fetcher: Callable[[str], dict[str, Any]] | None = None, pages: dict[str, str] | None = None) -> dict[str, Any]:
    """Resume -> seed profile. Without the requester's authorization nothing is read.

    fetch=False reads no link over the network. pages maps a listed link to page text the caller already has.
    """
    if authorized is not True:
        return {"status": "needs_authorization", "say": ask_text(), "verdict": "WAITING FOR YOUR CONFIRMATION", "next_options": NEXT_ASK}
    text, kind = read_resume(resume, filename)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    auth_id = "req-" + hashlib.sha256(("requester-authorized\n" + text).encode()).hexdigest()[:10]
    links = listed_links(lines)[:MAX_LINKS]
    read_pages = []
    for link in links:
        got: dict[str, Any]
        if pages and link["url"] in pages:
            got = {"status": "read", "text": pages[link["url"]]}
        elif fetcher is not None:
            got = fetcher(link["url"])
        elif fetch:
            got = fetch_public(link["url"])
        else:
            got = {"status": "skipped", "why": "links were not read (offline)"}
        read_pages.append({**link, **got})
    p = persona(lines, read_pages)
    signals = _signals(lines, p, auth_id)
    st = styletwin()
    mod = st.modulator.modulate(signals)
    keywords = [s["skill"] for s in p["skills"]][:40]
    seed = {**mod, "signals": signals, "personal_keywords": keywords, "status": "seed",
            "resume_decryptor": {
                "resume_kind": kind, "authorization": {"by": "requester", "confirmed": True, "id": auth_id},
                "listed_links": [{"url": x["url"], "listed_on": f"resume line {x['line']}", "status": x["status"],
                                  **({"why": x["why"]} if x.get("why") else {})} for x in read_pages],
                "persona": p,
                "provenance_note": "every trait names a resume line or a listed link",
                "proficiency_note": "proficiency_vector is the existing placeholder estimate; real scoring is a separate spec"}}
    seed["next_options"] = NEXT_DONE
    return {"status": "seed", "seed": seed, "say": render(seed), "verdict": "PROFILE BUILT", "next_options": NEXT_DONE}


_NOT_A_NAME = re.compile(r"resume|curriculum|vitae|cv\b|profile|summary|@|\d|https?://|www\.", re.I)


def _person_name(lines: list[str]) -> dict[str, Any] | None:
    """The name at the top of the resume, with its line. None when the first lines do not look like a name."""
    for n, line in enumerate(lines[:5], 1):
        head = re.split(r"\s*[|,;\u2022]\s*", _BULLET.sub("", line).strip())[0].strip()
        words = head.split()
        if 1 < len(words) <= 4 and not _NOT_A_NAME.search(head) and all(w[:1].isupper() for w in words if w[:1].isalpha()):
            return {"text": head, "provenance": _prov("resume", f"resume line {n}", line)}
    return None


def render(seed: dict[str, Any]) -> str:
    """The conversational reply, in the skill's output shape."""
    rd = seed["resume_decryptor"]
    p = rd["persona"]
    name = p.get("name")
    who = f" for {name['text']} ({name['provenance']['ref']})" if name else ""
    out = [f"Summary: Resume Decryptor built a seed profile{who} from the resume and the public links listed on it.",
           "Authorization: the requester confirmed they are authorized to process this resume.",
           "Skills: " + (", ".join(f"{s['skill']} ({s['provenance']['ref']})" for s in p["skills"]) or "none named"),
           "Experience patterns: " + ("; ".join(
               f"{x['provenance']['quote'].rstrip('.')} ({x['provenance']['ref']}): {x['pattern']}" if x["provenance"]["source"] == "resume"
               else f"{x['pattern']} ({x['provenance']['ref']})" for x in p["experience_patterns"]) or "none found"),
           "Communication style: " + "; ".join(f"{t['trait']} ({t['provenance']['ref']})" for t in p["communication_style"]),
           ]
    traj = p["career_trajectory"]
    refs = ", ".join(r["provenance"]["ref"] for r in traj["roles"])
    out.append(f"Career trajectory: {traj['path']}" + (f" ({refs})" if refs else ""))
    out.append("Public links listed on the resume: " + ("; ".join(
        f"{x['url']} ({x['listed_on']}): " + ("read" if x["status"] == "read" else f"skipped, {x.get('why', '')}")
        for x in rd["listed_links"]) or "none listed"))
    sp = seed["style_profile"]
    out.append(f"Seed profile: style profile {sp['profile_id']} with {len(sp['traits'])} traits; proficiency vector "
               f"(placeholder): " + ", ".join(f"{k} {v}" for k, v in seed["proficiency_vector"]["scores"].items()))
    out.append("Verdict: PROFILE BUILT")
    out.append("Next options:")
    out += [f"{i}. {o}" for i, o in enumerate(seed["next_options"][:3], 1)]
    return "\n".join(out)


def ask_text() -> str:
    return "\n".join(["Summary: Resume Decryptor needs your confirmation before it reads a resume.", f"Question: {ASK}",
                       "Verdict: WAITING FOR YOUR CONFIRMATION", "Next options:", *[f"{i}. {o}" for i, o in enumerate(NEXT_ASK, 1)]])


def from_base64(data: str) -> bytes:
    return base64.b64decode(data, validate=True)


__all__ += ["deliver"]
