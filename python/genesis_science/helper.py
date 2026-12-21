"""Bounded evidence-reading helper used by the app and the Secondary comparison.

This has no retrieval, tools, scientific write or real-world action authority.
The initial instruction is preserved from the existing pilot's CLOSED prompt.
"""

import hashlib
import json
from pathlib import Path

from .agents import request_model
from .common import GateError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VERSION = "v2"
KNOWLEDGE = ("source-integrity", "quantities")
REQUEST_LIMITS = {
    "chat_tokens": 1800,
    "response_tokens": 2800,
    "timeout_seconds": 55,
    "concise": True,
    "nvidia_temperature": 0.1,
}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def sources():
    return [
        {
            "id": f"K{index}",
            "path": f"data/secondary/knowledge/{name}.md",
            "text": (ROOT / f"data/secondary/knowledge/{name}.md").read_text(),
            "license": "CC0-1.0",
            "authorship": "Project-authored with coding-assistant help; team review pending",
        }
        for index, name in enumerate(KNOWLEDGE, 1)
    ]


def instructions(version=DEFAULT_VERSION):
    if version not in ("v1", "v2"):
        raise ValueError("Unknown instruction version")
    return (ROOT / f"data/secondary/instructions-{version}.txt").read_text().strip()


def messages(value, arm=DEFAULT_VERSION):
    if arm not in ("v1", "v2", "plain"):
        raise ValueError("Unknown comparison arm")
    if not isinstance(value, dict) or set(value) - {"question", "source_text", "language"}:
        raise ValueError("Use question, source_text and language only")
    question = value.get("question")
    source = value.get("source_text", "")
    language = value.get("language", "en")
    if (
        not isinstance(question, str)
        or not 3 <= len(question.strip()) <= 2000
        or not isinstance(source, str)
        or len(source) > 12000
        or language not in ("en", "th")
    ):
        raise ValueError("Use a 3–2000 character question and at most 12000 source characters")
    # The plain arm has identical question, evidence and knowledge bytes; it has
    # no system/role/vibe/rule instruction. Provider safety remains unchanged.
    context = {
        "question": question.strip(),
        "source_text": source,
        "language": language,
        "knowledge_sources": sources(),
    }
    result = [] if arm == "plain" else [{"role": "system", "content": instructions(arm)}]
    result.append(
        {"role": "user", "content": json.dumps(context, ensure_ascii=False, allow_nan=False)}
    )
    return result


def respond(value, arm=DEFAULT_VERSION):
    request = messages(value, arm)
    raw, provider = request_model(request, **REQUEST_LIMITS)
    if not raw.strip() or len(raw) > 24000:
        raise GateError("invalid_helper_answer", "Helper returned an empty or overlong answer")
    return {
        "answer": raw.strip(),
        "version": arm,
        "llm_used": True,
        "provider": provider,
        "request_sha256": digest(json.dumps(request, ensure_ascii=False, sort_keys=True)),
        "instruction_sha256": None if arm == "plain" else digest(instructions(arm)),
        "knowledge": [
            {key: s[key] for key in ("id", "path", "license", "authorship")}
            | {"sha256": digest(s["text"])}
            for s in sources()
        ],
        "limitations": [
            "Evidence-reading helper only; no retrieval or scientific workflow was run.",
            "No clinical validity or exhaustive privacy detection is established.",
            "No real-world action or contact with another person was performed.",
        ],
    }


def answer(value):
    """The app chooses a saved instruction version; no arbitrary system text is accepted."""
    if not isinstance(value, dict):
        raise ValueError("Expected a helper question")
    payload = value.copy()
    version = payload.pop("version", DEFAULT_VERSION)
    if version not in ("v1", "v2"):
        raise ValueError("Choose instruction version 1 or 2")
    return respond(payload, version)
