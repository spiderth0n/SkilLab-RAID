"""skillab-raid: talk, resume, serve, mcp, check."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .bridge import StyleTwinMissing
from .hallucination_fix import fix
from .interview import HARD_CAP, THRESHOLD, Interview
from .seed import deliver, save


def _options(items: list[str]) -> None:
    print("\nNext options:")
    for i, o in enumerate(items, 1):
        print(f"  {i}. {o}")


def talk(a: argparse.Namespace) -> int:
    rewriter = None
    if a.model:
        from .rewrite import from_router
        rewriter = from_router(a.model)
    iv = Interview(threshold=a.threshold, max_questions=a.max_questions, seed=a.seed, rewriter=rewriter, language=a.language)
    lines = iter(Path(a.answers).read_text(encoding="utf-8").splitlines()) if a.answers else None
    print(iv.start(consent=a.yes)["say"])
    while not iv.done:
        try:
            text = next(lines) if lines is not None else input("> ")
        except (EOFError, StopIteration, KeyboardInterrupt):
            text = "stop"
        if lines is not None:
            print("> " + text)
        print("\n" + iv.answer(text)["say"])
    if iv.state == "declined":
        return 0
    path = save(iv, a.out)
    seed = iv.seed()
    print(f"\nHow you work: {seed['style_summary']}")
    print("Your own words: " + (", ".join(seed["personal_keywords"]) or "none yet"))
    print(f"Saved to {path}")
    if a.router_url:
        try:
            deliver(seed, a.router_url)
            print("Loaded into the Router, waiting for your review.")
        except (OSError, ValueError) as exc:
            print(f"The Router did not take it: {exc}")
    _options([f"Review it: skillab-router style-twin load --profile {path}", "Change a trait in the Router's style-twin page",
              "Delete it: python -m styletwin revoke raid-interview"])
    return 0


def resume(a: argparse.Namespace) -> int:
    from . import resume_decryptor as rd

    if not a.authorized:
        print(rd.ask_text())
        return 3
    data: Any = sys.stdin.buffer.read() if a.file == "-" else a.file
    res = rd.decrypt(data, authorized=True, fetch=not a.offline, filename="" if a.file == "-" else a.file)
    seed = res["seed"]
    if a.out:
        Path(a.out).write_text(json.dumps(seed, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(seed, indent=2, ensure_ascii=False) if a.json else res["say"])
    if a.out and not a.json:
        print(f"Saved to {a.out}")
    if a.router_url:
        try:
            deliver(seed, a.router_url)
            print("Loaded into the Router, waiting for your review.")
        except (OSError, ValueError) as exc:
            print(f"The Router did not take it: {exc}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="skillab-raid", description="An interview that learns how you work, for people new to AI.")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("talk", help="have the interview here, in text")
    p.add_argument("--out", help="where to save the seed profile")
    p.add_argument("--answers", help="read the answers from a text file, one per line")
    p.add_argument("--router-url", help="load the result into this Router, for example http://127.0.0.1:8788")
    p.add_argument("--threshold", type=float, default=THRESHOLD, help="stop at this confidence (default %(default)s)")
    p.add_argument("--max-questions", type=int, default=HARD_CAP)
    p.add_argument("--model", help="reword questions with a Router provider, for example ollama:qwen2.5:1.5b")
    p.add_argument("--seed", type=int, help="repeat the same choice of questions (for tests)")
    p.add_argument("--language", help="hold it in this language, for example Hindi (needs SkilLab-Lingo); auto follows the first answer")
    p.add_argument("--yes", action="store_true", help="the person has already agreed")
    p = sub.add_parser("resume", help="Resume Decryptor: a resume (text, PDF or DOCX) into a style-twin seed profile")
    p.add_argument("file", help="the resume file, or - for resume text on stdin")
    p.add_argument("--authorized", action="store_true", help="you, the requester, confirm you are authorized to process this resume")
    p.add_argument("--offline", action="store_true", help="do not read the links listed on the resume")
    p.add_argument("--out", help="where to save the seed profile")
    p.add_argument("--json", action="store_true", help="print the seed profile as JSON")
    p.add_argument("--router-url", help="load the result into this Router, for example http://127.0.0.1:8788")
    p = sub.add_parser("serve", help="HTTP API, also what Ved talks to")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8791)
    p.add_argument("--router-url")
    sub.add_parser("mcp", help="MCP server on stdio")
    p = sub.add_parser("check", help="Hallucination Fix on a JSON record of answers, questions and seed")
    p.add_argument("record")
    a = ap.parse_args(argv)
    for s in (sys.stdin, sys.stdout):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    try:
        if a.cmd == "talk":
            return talk(a)
        if a.cmd == "resume":
            return resume(a)
        if a.cmd == "serve":
            from .http_api import make_server
            from .service import Service
            srv = make_server(Service(router_url=a.router_url), a.host, a.port)
            print(f"SkilLab-RAID on http://{a.host}:{srv.server_address[1]}")
            _options(["Start Ved's interview: ved interview", "POST /v1/interviews", "Stop with Ctrl-C"])
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                srv.server_close()
            return 0
        if a.cmd == "mcp":
            from .mcp_server import serve
            serve()
            return 0
        if a.cmd == "check":
            rep = fix(json.loads(sys.stdin.read() if a.record == "-" else Path(a.record).read_text(encoding="utf-8")))
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep["verdict"] == "clean" else 1
    except (StyleTwinMissing, ValueError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    ap.print_help()
    _options(["Start the interview: skillab-raid talk", "Serve it for Ved: skillab-raid serve", "Use it from an agent: skillab-raid mcp"])
    return 0
