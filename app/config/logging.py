import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

# Patterns that must never appear in logs
_SECRET_PATTERNS = [
    re.compile(r"(nvapi-[A-Za-z0-9_\-]{8,})", re.IGNORECASE),
    re.compile(r"(gh[pousr]_[A-Za-z0-9_]{8,})", re.IGNORECASE),
    re.compile(r"(Bearer\s+[A-Za-z0-9\-_\.=]{12,})", re.IGNORECASE),
    re.compile(r"(sk-[A-Za-z0-9_\-]{12,})", re.IGNORECASE),
    re.compile(r"(-----BEGIN [A-Z ]+ PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+ PRIVATE KEY-----)"),
]


def redact_secrets(text: str) -> str:
    """Scrub API keys, tokens, and private keys from log messages."""
    redacted = text
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


class RedactingJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingJsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
