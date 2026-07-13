"""Structured JSON logging + secret scrubber (spec §FR-MON-01, §11)."""

from __future__ import annotations

import io
import json
import logging

from bot.ops.logging import (
    REDACTION,
    JsonFormatter,
    SecretScrubber,
    configure_logging,
    get_logger,
)


def test_scrubber_redacts_known_secret():
    scr = SecretScrubber(["supersecrettoken123"])
    assert scr.scrub("Authorization: supersecrettoken123") == f"Authorization: {REDACTION}"


def test_scrubber_ignores_short_values():
    scr = SecretScrubber(["ab"])  # below min_len
    assert scr.scrub("value ab here") == "value ab here"


def test_scrubber_longest_first():
    scr = SecretScrubber(["secret", "secretlonger"])
    out = scr.scrub("secretlonger and secret")
    assert "secretlonger" not in out
    assert out.count(REDACTION) == 2


def test_formatter_emits_json_with_core_fields():
    rec = logging.LogRecord("bot.x", logging.INFO, __file__, 1, "hello", None, None)
    text = JsonFormatter().format(rec)
    obj = json.loads(text)
    assert obj["level"] == "INFO"
    assert obj["logger"] == "bot.x"
    assert obj["msg"] == "hello"
    assert obj["ts"].endswith("+00:00")  # UTC


def test_formatter_scrubs_secret_in_extra_field():
    scrubber = SecretScrubber(["topsecretvalue1"])
    rec = logging.LogRecord("bot.x", logging.INFO, __file__, 1, "auth", None, None)
    rec.token = "topsecretvalue1"  # attached via extra=
    obj = json.loads(JsonFormatter(scrubber).format(rec))
    assert obj["token"] == REDACTION
    assert "topsecretvalue1" not in json.dumps(obj)


def test_configure_logging_end_to_end_scrubs():
    scrubber = configure_logging("INFO", secrets=["myapikeyvalue12345"])
    logger = get_logger("test")  # child of "bot"; propagates to the bot handler
    # The handler lives on the "bot" logger, not the child. Capture its stream.
    buf = io.StringIO()
    handler = logging.getLogger("bot").handlers[0]
    orig = handler.stream  # StreamHandler
    handler.setStream(buf)
    try:
        logger.info("using key", extra={"api_key": "myapikeyvalue12345"})
    finally:
        handler.setStream(orig)
    out = buf.getvalue()
    assert "myapikeyvalue12345" not in out
    assert REDACTION in out
    # scrubber can learn new secrets after configuration
    scrubber.add("anothersecret999")
    assert scrubber.scrub("x anothersecret999 y") == f"x {REDACTION} y"
