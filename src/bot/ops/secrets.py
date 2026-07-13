"""Secrets handling (spec §11).

Secrets come from the environment (or a secrets manager) **only** — never from
code, committed config, or logs. This module:

- declares which env vars are required given a config (alert channels, data
  provider, broker account),
- loads them and fails hard if any are missing,
- runs the environment↔credential cross-check (paper vs. live), and
- exposes the sensitive values so the log scrubber can redact them.

IBKR specifics: the bot authenticates through IB Gateway/TWS (the human logs the
Gateway in), so there is no API secret to carry for the trading connection
itself. What we *can* and must check is the account identifier — paper accounts
are ``DU…`` and live accounts are ``U…`` — which gives us a concrete, hard
implementation of "refuse to start if env and credentials disagree" (§10).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.config.schema import BotConfig

# Always required.
IBKR_ACCOUNT_ENV = "IBKR_ACCOUNT_ID"

# Required only when the corresponding alert channel is enabled (§10 ops.alert_channels).
ALERT_CHANNEL_SECRETS: dict[str, list[str]] = {
    "slack": ["SLACK_WEBHOOK_URL"],
    "sms": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "ALERT_SMS_TO"],
    "discord": ["DISCORD_WEBHOOK_URL"],
    "log": [],  # writing to the local log needs no secret
}

# Required only when the corresponding data provider is selected.
DATA_PROVIDER_SECRETS: dict[str, list[str]] = {
    "ibkr": [],  # market data flows through the Gateway session
    "polygon": ["POLYGON_API_KEY"],
}

# Minimum length for a value to be treated as a redactable secret. Guards against
# turning a short/empty value into an over-eager redaction of unrelated log text.
_MIN_REDACT_LEN = 6


class SecretsError(Exception):
    """Raised when a required secret is missing or env↔credential check fails."""


@dataclass(frozen=True)
class Secrets:
    """Resolved secret material for a run.

    ``values`` maps env-var name → value. ``ibkr_account_id`` is broken out
    because the reconciler and the env-check both need it.
    """

    ibkr_account_id: str
    values: dict[str, str] = field(default_factory=dict)

    def sensitive_values(self) -> set[str]:
        """Every value that must be scrubbed from logs (§11 log scrubber)."""
        out = {v for v in self.values.values() if v and len(v) >= _MIN_REDACT_LEN}
        if self.ibkr_account_id and len(self.ibkr_account_id) >= _MIN_REDACT_LEN:
            out.add(self.ibkr_account_id)
        return out


def _required_env_vars(cfg: BotConfig) -> list[str]:
    required = [IBKR_ACCOUNT_ENV]
    for provider in {cfg.data.provider, cfg.data.history_provider}:
        required.extend(DATA_PROVIDER_SECRETS.get(provider, []))
    for channel in cfg.ops.alert_channels:
        required.extend(ALERT_CHANNEL_SECRETS.get(channel, []))
    # De-duplicate while preserving order.
    seen: set[str] = set()
    ordered: list[str] = []
    for name in required:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def validate_account_env(env: str, account_id: str) -> None:
    """Refuse to start on an env↔account mismatch (§10).

    IBKR paper accounts begin with ``DU``; live accounts begin with ``U`` (but
    not ``DU``). A mismatch is a hard error either direction.
    """
    acct = account_id.strip().upper()
    if not acct:
        raise SecretsError(f"{IBKR_ACCOUNT_ENV} is empty")
    is_paper_account = acct.startswith("DU")
    if env == "paper" and not is_paper_account:
        raise SecretsError(
            f"env=paper but {IBKR_ACCOUNT_ENV}={_mask(acct)} is not a paper (DU…) account"
        )
    if env == "live" and is_paper_account:
        raise SecretsError(
            f"env=live but {IBKR_ACCOUNT_ENV}={_mask(acct)} is a paper (DU…) account"
        )


def load_secrets(cfg: BotConfig, env: Mapping[str, str]) -> Secrets:
    """Resolve all required secrets for ``cfg`` from ``env``; fail hard on gaps."""
    required = _required_env_vars(cfg)
    values: dict[str, str] = {}
    missing: list[str] = []
    for name in required:
        val = env.get(name)
        if val is None or val == "":
            missing.append(name)
        else:
            values[name] = val
    if missing:
        raise SecretsError(
            "missing required secret environment variable(s): " + ", ".join(missing)
        )

    account_id = values[IBKR_ACCOUNT_ENV]
    validate_account_env(cfg.env, account_id)
    return Secrets(ibkr_account_id=account_id, values=values)


def _mask(value: str) -> str:
    """Mask a value for inclusion in an *error message* (errors aren't scrubbed)."""
    if len(value) <= 4:
        return "…"
    return value[:2] + "…" + value[-2:]
