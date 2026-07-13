"""Structured JSON logging + secret scrubber (spec §FR-MON-01, §11).

Every decision chain is logged as structured JSON so a trade is fully
reconstructable from logs (design principle #5). The ``SecretScrubber`` is
applied to the *final* serialized line, so no sensitive value can escape
regardless of which field carried it — this is the tested log scrubber §11
requires.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from datetime import UTC, datetime

REDACTION = "***REDACTED***"

# Standard LogRecord attributes we don't want to duplicate into the JSON payload;
# anything else attached via ``extra=`` is treated as a structured field.
_RESERVED = frozenset(
    {
        "args", "asctime", "created", "exc_info", "exc_text", "filename",
        "funcName", "levelname", "levelno", "lineno", "module", "msecs",
        "message", "msg", "name", "pathname", "process", "processName",
        "relativeCreated", "stack_info", "thread", "threadName", "taskName",
    }
)


class SecretScrubber:
    """Redacts known secret values from any text passed through ``scrub``.

    Values shorter than ``min_len`` are ignored to avoid over-redaction. Secrets
    are replaced longest-first so a value that contains another still fully hides.
    """

    def __init__(self, secrets: Iterable[str] = (), min_len: int = 6) -> None:
        self._min_len = min_len
        self._secrets: list[str] = []
        for s in secrets:
            self.add(s)

    def add(self, value: str) -> None:
        if value and len(value) >= self._min_len and value not in self._secrets:
            self._secrets.append(value)
            # Longest first so overlapping secrets are fully masked.
            self._secrets.sort(key=len, reverse=True)

    def scrub(self, text: str) -> str:
        for secret in self._secrets:
            if secret in text:
                text = text.replace(secret, REDACTION)
        return text


class JsonFormatter(logging.Formatter):
    """Serializes records to a single-line JSON object, then scrubs secrets."""

    def __init__(self, scrubber: SecretScrubber | None = None) -> None:
        super().__init__()
        self.scrubber = scrubber

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)

        text = json.dumps(payload, default=str, sort_keys=True)
        if self.scrubber is not None:
            text = self.scrubber.scrub(text)
        return text


def configure_logging(
    level: str | int = "INFO",
    secrets: Iterable[str] = (),
) -> SecretScrubber:
    """Install the JSON formatter + scrubber on the ``bot`` logger.

    Returns the ``SecretScrubber`` so callers can register more secrets as they
    are resolved. Idempotent: re-calling replaces handlers rather than stacking.
    """
    scrubber = SecretScrubber(secrets)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter(scrubber))

    logger = logging.getLogger("bot")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False  # don't double-log through the root handler
    return scrubber


def get_logger(name: str) -> logging.Logger:
    """Return a child of the ``bot`` logger (e.g. ``bot.oms``)."""
    return logging.getLogger(f"bot.{name}")
