"""Credential redaction applied to every output path (stdout, stderr, errors)."""

from __future__ import annotations

import os
import re

_MASK = "***redacted***"

_PATTERNS = [
    re.compile(r"ufx_[A-Za-z0-9_\-]{4,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._\-]{8,}"),
]

_PROTOCOL_KEYS = frozenset({
    "schema", "ok", "data", "error", "type", "code", "message", "details",
    "retryable", "retry_after_sec", "outcome", "request_id",
    "run", "run_id", "workspace_id", "state", "status", "web_url", "approval_url",
    "question", "questions", "question_id", "answer_schema", "answer_examples",
    "credential_id", "client_name", "scopes", "budget", "wallet", "credential",
    "auto_approve_limit", "command_id", "intent_id", "platform", "handoff_url",
    "visibility", "cover_id", "orientation", "language", "method",
})

_PROTOCOL_ENUM_FIELDS = frozenset({
    "schema", "state", "status", "type", "code", "method", "visibility", "platform", "orientation",
})


def _env_token() -> str:
    return (os.environ.get("UNFOLDX_TOKEN") or "").strip()


def _redact_patterns(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) + _MASK) if m.groups() else _MASK, text)
    return text


def redact_text(text: str) -> str:
    token = _env_token()
    if token and token in text:
        text = text.replace(token, _MASK)
    return _redact_patterns(text)


def _unique_key(container: dict, key: str) -> str:
    if key not in container:
        return key
    idx = 2
    while f"{key}#{idx}" in container:
        idx += 1
    return f"{key}#{idx}"


def redact(value, *, _field: str | None = None):
    """Recursively redact strings and untrusted dict keys inside JSON-like structures."""
    if isinstance(value, str):
        if _field in _PROTOCOL_ENUM_FIELDS:
            return _redact_patterns(value)
        return redact_text(value)
    if isinstance(value, dict):
        result: dict = {}
        for key, item in value.items():
            safe_key = key if (isinstance(key, str) and key in _PROTOCOL_KEYS) else (
                redact_text(key) if isinstance(key, str) else key
            )
            out_key = _unique_key(result, safe_key) if isinstance(safe_key, str) else safe_key
            result[out_key] = redact(item, _field=key if isinstance(key, str) else None)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
