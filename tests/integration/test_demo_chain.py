"""Phase 0 exit criterion (spec §17): config validation + log audit of a dummy
event chain, exercised end-to-end through main.py."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from bot.main import main

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def demo_config(tmp_path, paper_env, monkeypatch):
    """A paper config pointed at a temp DB, with a full valid environment."""
    cfg = yaml.safe_load((REPO / "config" / "paper.yaml").read_text())
    cfg["ops"]["db_path"] = str(tmp_path / "demo.db")
    p = tmp_path / "paper.yaml"
    p.write_text(yaml.safe_dump(cfg))
    for k, v in paper_env.items():
        monkeypatch.setenv(k, v)
    return p


def test_check_mode_passes_with_valid_env(demo_config, capsys):
    assert main(["--config", str(demo_config), "--check"]) == 0


def test_check_mode_fails_without_secrets(demo_config, monkeypatch):
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    assert main(["--config", str(demo_config), "--check"]) == 2


def test_check_mode_scrubs_account_id(demo_config, capsys):
    rc = main(["--config", str(demo_config), "--check"])
    # Structured logs go to stderr via the JSON StreamHandler.
    err = capsys.readouterr().err
    assert rc == 0
    # The account id must never appear verbatim in logs (§11).
    assert "DU1234567" not in err
    assert "REDACTED" in err


def test_demo_runs_and_reconstructs_chain(demo_config, capsys):
    rc = main(["--config", str(demo_config), "--demo"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "reconstructed decision chain" in out
    assert '"state": "FILLED"' in out
    assert "fully reconstructed from the DB" in out


def test_demo_persists_to_db(demo_config):
    from bot.config import load_config
    from bot.db import Database

    assert main(["--config", str(demo_config), "--demo"]) == 0
    cfg = load_config(demo_config)
    db = Database(cfg.ops.db_path)
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) c FROM signals").fetchone()["c"] == 1
    assert conn.execute("SELECT COUNT(*) c FROM fills").fetchone()["c"] == 1
    # Event log recorded the full chain incl. the Appendix D decision record.
    kinds = {r["kind"] for r in conn.execute("SELECT kind FROM event_log")}
    assert {"BAR", "SIGNAL", "ORDER", "FILL", "DECISION"} <= kinds
    assert db.latest_snapshot() is not None
    db.close()
