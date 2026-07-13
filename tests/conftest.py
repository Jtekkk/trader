"""Shared fixtures."""

from __future__ import annotations

import pytest


@pytest.fixture
def paper_env() -> dict[str, str]:
    """A complete, valid environment for config/paper.yaml (slack + sms channels)."""
    return {
        "IBKR_ACCOUNT_ID": "DU1234567",
        "SLACK_WEBHOOK_URL": "https://hooks.slack.example/T000/B000/abcdefghijklmnop",
        "TWILIO_ACCOUNT_SID": "ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        "TWILIO_AUTH_TOKEN": "authtoken0123456789abcdef0123456789",
        "TWILIO_FROM_NUMBER": "+15005550006",
        "ALERT_SMS_TO": "+15005550009",
    }
