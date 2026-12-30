"""Optional: let a local model reword a question. The rules still decide what may be asked.

It uses the Router's own providers (for example ollama:qwen2.5:1.5b). A rewrite that brings in a single word from outside
the question and the person's answers is thrown away and the original is asked.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

PROMPT = ("Reword this interview question so it sounds natural when spoken. Keep every quoted word exactly. "
          "Do not add examples, tools, names or facts. Reply with the question only.\n\n")


def make_rewriter(provider: Any) -> Callable[[str], str]:
    def rewrite(question: str) -> str:
        try:
            return (provider.complete([{"role": "user", "content": PROMPT + question}], max_tokens=120).text or "").strip().strip('"')
        except Exception:  # noqa: BLE001 - no model, no rewrite
            return ""
    return rewrite


def from_router(spec: str) -> Callable[[str], str]:
    try:
        from skillab_router.providers import make_provider
    except ImportError as exc:
        raise RuntimeError("--model needs SkilLab-Router installed; without it RAID uses its own wording") from exc
    return make_rewriter(make_provider(spec))
