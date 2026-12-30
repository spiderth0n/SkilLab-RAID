"""Small HTTP API on the standard library.

POST /v1/interviews                  {"consent"?: bool, "threshold"?, "max_questions"?, "language"?}
POST /v1/interviews/{id}/answers     {"text": "..."}
GET  /v1/interviews/{id}             progress, for programs
GET  /v1/interviews/{id}/seed        the seed profile, once finished
DELETE /v1/interviews/{id}           forget the answers
POST /v1/ved/turn                    {"session_id"?, "text"?, "language"?} -> {"session_id", "say", "done"}
POST /v1/check                       a record for Hallucination Fix
POST /v1/resume-decryptor            {"authorized": bool, "text" | "content_base64" + "filename", "fetch"?: bool, "pages"?: {url: text}}
GET  /healthz

It listens on 127.0.0.1. For any other address SKILLAB_RAID_KEY must be set, and callers send it as a Bearer token.
"""

from __future__ import annotations

import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .bridge import StyleTwinMissing
from .service import Service

MAX_BODY = 1_000_000
LOCAL = ("127.0.0.1", "localhost", "::1")
_ONE = re.compile(r"/v1/interviews/([\w-]+)(/answers|/seed)?")


def make_server(service: Service, host: str = "127.0.0.1", port: int = 8791) -> ThreadingHTTPServer:
    key = os.environ.get("SKILLAB_RAID_KEY", "")
    if host not in LOCAL and not key:
        raise ValueError("set SKILLAB_RAID_KEY before listening on anything but this machine")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # answers never reach a log
            return

        def _send(self, code: int, data: Any) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict[str, Any]:
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                raise ValueError("the request is too large")
            data = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(data, dict):
                raise ValueError("send a JSON object")
            return data

        def _handle(self) -> None:
            path, one = self.path.split("?")[0], _ONE.fullmatch(self.path.split("?")[0])
            if path == "/healthz":
                return self._send(200, {"ok": True, "service": "skillab-raid"})
            if key and not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {key}".encode()):
                return self._send(401, {"error": "missing or wrong key"})
            # A web page can post plain text to localhost without asking; JSON makes the browser ask first.
            if self.command == "POST" and "application/json" not in self.headers.get("Content-Type", ""):
                return self._send(415, {"error": "send application/json"})
            try:
                if self.command == "POST":
                    b = self._body()
                    if path == "/v1/interviews":
                        return self._send(200, service.start(b.get("consent") is True, threshold=b.get("threshold"), max_questions=b.get("max_questions"), language=b.get("language")))
                    if path == "/v1/ved/turn":
                        return self._send(200, service.ved_turn(str(b.get("text") or ""), b.get("session_id"), b.get("language")))
                    if path == "/v1/resume-decryptor":
                        from . import resume_decryptor as rd
                        if b.get("authorized") is not True:
                            return self._send(200, {"status": "needs_authorization", "say": rd.ask_text(), "next_options": rd.NEXT_ASK})
                        data = rd.from_base64(b["content_base64"]) if b.get("content_base64") else str(b.get("text") or "")
                        return self._send(200, rd.decrypt(data, authorized=True, fetch=b.get("fetch") is True, filename=str(b.get("filename") or ""),
                                                          pages=b.get("pages") if isinstance(b.get("pages"), dict) else None))
                    if path == "/v1/check":
                        return self._send(200, service.check(b))
                    if one and one[2] == "/answers":
                        return self._send(200, service.answer(one[1], str(b.get("text") or "")))
                elif one and self.command == "GET" and one[2] in (None, "/seed"):
                    return self._send(200, service.seed(one[1]) if one[2] else service.status(one[1]))
                elif one and self.command == "DELETE" and not one[2]:
                    return self._send(200, service.forget(one[1]))
                return self._send(404, {"error": "no such address", "next_options": ["POST /v1/interviews", "POST /v1/ved/turn", "POST /v1/resume-decryptor"]})
            except KeyError as exc:
                return self._send(404, {"error": str(exc.args[0]), "next_options": ["POST /v1/interviews"]})
            except (ValueError, TypeError) as exc:
                return self._send(400, {"error": str(exc)})
            except StyleTwinMissing as exc:
                return self._send(503, {"error": str(exc)})

        do_GET = do_POST = do_DELETE = _handle  # noqa: N815

    return ThreadingHTTPServer((host, port), Handler)
