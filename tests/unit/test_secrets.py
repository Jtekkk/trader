"""Secret resolution + env↔credential guard (spec §10, §11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from bot.config import load_config
from bot.ops.secrets import SecretsError, load_secrets, validate_account_env

REPO = Path(__file__).resolve().parents[2]


def _paper_cfg():
    return load_config(REPO / "config" / "paper.yaml")


def _live_cfg():
    return load_config(REPO / "config" / "live.yaml")


def test_valid_paper_env_resolves(paper_env):
    secrets = load_secrets(_paper_cfg(), paper_env)
    assert secrets.ibkr_account_id == "DU1234567"
    assert "SLACK_WEBHOOK_URL" in secrets.values
    assert "TWILIO_AUTH_TOKEN" in secrets.values


def test_missing_account_rejected(paper_env):
    del paper_env["IBKR_ACCOUNT_ID"]
    with pytest.raises(SecretsError, match="IBKR_ACCOUNT_ID"):
        load_secrets(_paper_cfg(), paper_env)


def test_missing_slack_secret_rejected(paper_env):
    del paper_env["SLACK_WEBHOOK_URL"]
    with pytest.raises(SecretsError, match="SLACK_WEBHOOK_URL"):
        load_secrets(_paper_cfg(), paper_env)


def test_missing_twilio_secret_rejected(paper_env):
    del paper_env["ALERT_SMS_TO"]
    with pytest.raises(SecretsError, match="ALERT_SMS_TO"):
        load_secrets(_paper_cfg(), paper_env)


def test_paper_env_with_live_account_rejected(paper_env):
    paper_env["IBKR_ACCOUNT_ID"] = "U7654321"  # live account in a paper env
    with pytest.raises(SecretsError, match="paper.*not a paper|not a paper"):
        load_secrets(_paper_cfg(), paper_env)


def test_live_env_with_paper_account_rejected(paper_env):
    # live.yaml only needs the account + alert secrets; reuse paper_env values.
    paper_env["IBKR_ACCOUNT_ID"] = "DU1234567"  # paper account in a live env
    with pytest.raises(SecretsError, match="live.*paper|is a paper"):
        load_secrets(_live_cfg(), paper_env)


def test_validate_account_env_directly():
    validate_account_env("paper", "DU999")  # ok
    validate_account_env("live", "U123456")  # ok
    with pytest.raises(SecretsError):
        validate_account_env("paper", "U123456")
    with pytest.raises(SecretsError):
        validate_account_env("live", "DU999")
    with pytest.raises(SecretsError):
        validate_account_env("paper", "")


def test_sensitive_values_include_secrets(paper_env):
    secrets = load_secrets(_paper_cfg(), paper_env)
    sv = secrets.sensitive_values()
    assert paper_env["SLACK_WEBHOOK_URL"] in sv
    assert paper_env["TWILIO_AUTH_TOKEN"] in sv
    assert "DU1234567" in sv
