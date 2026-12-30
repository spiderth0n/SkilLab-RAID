"""MCP server on stdio (newline-delimited JSON-RPC), the same shape as the Router's."""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from . import __version__
from .service import Service

_ID = {"session_id": {"type": "string"}}


def _tool(name: str, description: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"name": name, "description": description, "inputSchema": {"type": "object", "properties": props, "required": required}}


TOOLS = [
    _tool("raid_start", "Start an interview about how a person works. Read 'say' to them word for word. It asks for permission first.",
          {"consent": {"type": "boolean", "description": "true only if the person already agreed"},
           "threshold": {"type": "number"}, "max_questions": {"type": "integer", "minimum": 1, "maximum": 30},
           "language": {"type": "string", "description": "hold it in this language, for example Hindi; auto follows the first answer"}}, []),
    _tool("raid_answer", "Pass on what the person said, in their words. Returns the next line to say, and done when it is over.",
          {**_ID, "text": {"type": "string"}}, ["session_id", "text"]),
    _tool("raid_status", "Progress of an interview for the calling program. Do not read it out.", _ID, ["session_id"]),
    _tool("raid_seed", "The finished seed profile: style profile, proficiency vector, personal keywords and confidence score.", _ID, ["session_id"]),
    _tool("raid_forget", "Forget an interview's answers.", _ID, ["session_id"]),
    _tool("raid_resume_decryptor", "Resume Decryptor: turn a resume into a style-twin seed profile, reading only the public links listed on it. "
          "Set authorized true only after the requester confirmed they are authorized to process this resume.",
          {"authorized": {"type": "boolean", "description": "true only if the requester confirmed they are authorized to process this resume"},
           "text": {"type": "string", "description": "the resume text"},
           "content_base64": {"type": "string", "description": "a PDF, DOCX or text resume, base64"},
           "filename": {"type": "string"}, "fetch": {"type": "boolean", "description": "read the listed public links (default false)"},
           "pages": {"type": "object", "description": "listed link -> page text you already have"}}, []),
    _tool("raid_check", "Hallucination Fix: check questions and a seed profile against the person's answers; corrects or quarantines.",
          {"record": {"type": "object", "description": "{answers, questions, seed}"}}, ["record"]),
]


def call(service: Service, name: str, a: dict[str, Any]) -> Any:
    if name == "raid_start":
        return service.start(a.get("consent") is True, threshold=a.get("threshold"), max_questions=a.get("max_questions"), language=a.get("language"))
    if name == "raid_answer":
        return service.answer(a["session_id"], str(a["text"]))
    if name == "raid_status":
        return service.status(a["session_id"])
    if name == "raid_seed":
        return service.seed(a["session_id"])
    if name == "raid_forget":
        return service.forget(a["session_id"])
    if name == "raid_resume_decryptor":
        from . import resume_decryptor as rd
        if a.get("authorized") is not True:
            return {"status": "needs_authorization", "say": rd.ask_text(), "next_options": rd.NEXT_ASK}
        data = rd.from_base64(a["content_base64"]) if a.get("content_base64") else str(a.get("text") or "")
        return rd.decrypt(data, authorized=True, fetch=a.get("fetch") is True, filename=str(a.get("filename") or ""),
                          pages=a.get("pages") if isinstance(a.get("pages"), dict) else None)
    if name == "raid_check":
        return service.check(a["record"])
    raise ValueError(f"unknown tool {name}")


def handle(service: Service, msg: dict[str, Any]) -> dict[str, Any] | None:
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None
    if method == "initialize":
        result: Any = {"protocolVersion": params.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}},
                       "serverInfo": {"name": "skillab-raid", "version": __version__}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            out = call(service, params.get("name", ""), params.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "isError": False}
        except Exception as exc:  # noqa: BLE001 - tool errors go back to the client
            result = {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(service: Service | None = None, stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    service, stdin, stdout = service or Service(), stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        if not line.strip():
            continue
        try:
            reply = handle(service, json.loads(line))
        except (ValueError, AttributeError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()


def main() -> None:
    for s in (sys.stdin, sys.stdout):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    serve()
