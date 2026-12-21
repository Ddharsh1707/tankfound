"""Document intelligence: propose input values from an uploaded PDF using Claude.

Claude only *reads* documents. Every value it returns comes back unverified,
with its page and a short quote, for the engineer to accept or reject. It never
produces a design number and nothing it returns is used until accepted.
Requires ANTHROPIC_API_KEY; model set by ANTHROPIC_MODEL.
"""
from __future__ import annotations

import io
import json
import os
import re
from typing import Any, Callable, Optional

from pypdf import PdfReader

from .design.schema import FIELDS

DEFAULT_MODEL = "claude-sonnet-5-5"


class ExtractionUnavailable(RuntimeError):
    pass


def pdf_pages(data: bytes, max_pages: int = 60) -> list[str]:
    reader = PdfReader(io.BytesIO(data))
    return [(p.extract_text() or "") for p in reader.pages[:max_pages]]


def build_prompt(pages: list[str]) -> str:
    fields = "\n".join(f"- {f.key}: {f.label} [{f.unit}]" for f in FIELDS if f.kind != "choice")
    doc = "\n\n".join(f"<page n=\"{i + 1}\">\n{t}\n</page>" for i, t in enumerate(pages))
    return (
        "You are reading an engineering document for a storage tank foundation design. Find values for the "
        "parameters below ONLY where the document states them explicitly. Do not calculate, infer or convert "
        "anything except a plain unit change, which you must state. If a parameter is not stated, leave it out.\n\n"
        f"Parameters (key: description [unit]):\n{fields}\n\n"
        "Return ONLY a JSON array; each item: {\"key\": ..., \"value\": number, \"unit\": ..., \"page\": int, "
        "\"quote\": \"exact short text from the page (max 15 words)\", \"note\": \"unit conversion or ambiguity, "
        "else empty\"}.\n\n" + doc)


def parse_response(text: str) -> list[dict[str, Any]]:
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    keys = {f.key: f for f in FIELDS}
    out = []
    for it in items:
        k = it.get("key")
        if k not in keys or not isinstance(it.get("value"), (int, float)):
            continue
        out.append({"key": k, "label": keys[k].label, "value": float(it["value"]), "unit": it.get("unit", ""),
                    "expected_unit": keys[k].unit, "page": it.get("page"), "quote": str(it.get("quote", ""))[:200],
                    "note": str(it.get("note", "")), "verified": False})
    return out


def _default_call(prompt: str) -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ExtractionUnavailable("Document extraction needs ANTHROPIC_API_KEY set on the engine server.")
    import anthropic
    client = anthropic.Anthropic(api_key=key)
    msg = client.messages.create(model=os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL), max_tokens=4000,
                                 messages=[{"role": "user", "content": prompt}])
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def extract(data: bytes, document_name: str, current: Optional[dict[str, Any]] = None,
            call: Callable[[str], str] = _default_call) -> dict[str, Any]:
    pages = pdf_pages(data)
    if not any(p.strip() for p in pages):
        return {"document": document_name, "items": [], "message": "No text layer found (scanned PDF?)."}
    items = parse_response(call(build_prompt(pages)))
    for it in items:
        it["source"] = f"{document_name} p.{it['page']} (AI-extracted, engineer to confirm)"
        cur = (current or {}).get(it["key"])
        if cur not in (None, ""):
            try:
                c = float(cur)
                it["current"] = c
                it["conflict"] = abs(c - it["value"]) > 0.01 * max(abs(c), abs(it["value"]), 1e-9)
            except (TypeError, ValueError):
                pass
    return {"document": document_name, "items": items, "pages": len(pages)}
