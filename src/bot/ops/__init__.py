"""Ops: structured logging, secret scrubbing, secrets loading, audit records."""

from bot.ops.audit import build_audit_record
from bot.ops.logging import SecretScrubber, configure_logging, get_logger
from bot.ops.secrets import Secrets, SecretsError, load_secrets

__all__ = [
    "build_audit_record",
    "SecretScrubber",
    "configure_logging",
    "get_logger",
    "Secrets",
    "SecretsError",
    "load_secrets",
]
