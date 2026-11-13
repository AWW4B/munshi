"""Secret scrubbing shared by the request log and the logging system. Credentials never belong in a log line."""

from __future__ import annotations

import logging
import re

SECRET_PATTERNS = [
    (re.compile(r"\b(?:sk|xai|pk|rk)-[A-Za-z0-9_\-]{12,}\b"), "[secret]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{12,}", re.I), "Bearer [secret]"),
    (re.compile(r"(?i)\b(api[_-]?key|secret|token|password|authorization)(\s*[=:]\s*)(?!Bearer\b|\[secret\])([^\s,;\"']{6,})"), r"\1\2[secret]"),
]


def scrub_secrets(text):
    if not text or not isinstance(text, str):
        return text
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class SecretFilter(logging.Filter):
    """Redacts secrets from a record's message and its arguments."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a bad format string must not break logging
            return True
        scrubbed = scrub_secrets(message)
        if scrubbed != message:
            record.msg, record.args = scrubbed, ()
        return True


class ScrubbingFormatter(logging.Formatter):
    """Scrubs the final text, including the traceback of an exception, which a filter never sees: the formatter appends it afterwards."""

    def format(self, record: logging.LogRecord) -> str:
        return scrub_secrets(super().format(record))


def install(logger_name: str = "") -> None:
    """Make every handler of this logger (the root logger by default) scrub secrets from what it writes."""
    for handler in logging.getLogger(logger_name).handlers:
        if not any(isinstance(f, SecretFilter) for f in handler.filters):
            handler.addFilter(SecretFilter())
        current = handler.formatter
        if not isinstance(current, ScrubbingFormatter):
            handler.setFormatter(ScrubbingFormatter(getattr(current, "_fmt", None), getattr(current, "datefmt", None)))
