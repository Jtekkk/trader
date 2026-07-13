"""Config validation must fail hard on bad input (spec §10)."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
import yaml

from bot.config import ConfigError, load_config

REPO = Path(__file__).resolve().parents[2]


def _write(tmp_path: Path, cfg: dict) -> Path:
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


def _valid_dict() -> dict:
    return yaml.safe_load((REPO / "config" / "paper.yaml").read_text())


def test_paper_yaml_loads():
    cfg = load_config(REPO / "config" / "paper.yaml")
    assert cfg.env == "paper"
    assert cfg.instruments == ["AAPL", "MSFT", "SPY"]
    assert cfg.execution.broker == "ibkr"


def test_live_yaml_loads():
    cfg = load_config(REPO / "config" / "live.yaml")
    assert cfg.env == "live"
    assert cfg.risk.per_trade_risk == 0.0025


def test_instruments_uppercased_and_deduped(tmp_path):
    d = _valid_dict()
    d["instruments"] = ["aapl", " msft "]
    cfg = load_config(_write(tmp_path, d))
    assert cfg.instruments == ["AAPL", "MSFT"]


def test_unknown_key_rejected(tmp_path):
    d = _valid_dict()
    d["risk"]["bogus_key"] = 1
    with pytest.raises(ConfigError, match="bogus_key|Extra inputs"):
        load_config(_write(tmp_path, d))


def test_missing_key_rejected(tmp_path):
    d = _valid_dict()
    del d["risk"]["max_drawdown"]
    with pytest.raises(ConfigError, match="max_drawdown|Field required"):
        load_config(_write(tmp_path, d))


def test_leverage_over_one_rejected(tmp_path):
    d = _valid_dict()
    d["risk"]["max_gross_exposure"] = 1.5  # no leverage in v1
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, d))


def test_absurd_per_trade_risk_rejected(tmp_path):
    d = _valid_dict()
    d["risk"]["per_trade_risk"] = 0.75  # 75% — almost certainly a typo
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, d))


def test_tp_below_stop_rejected(tmp_path):
    d = _valid_dict()
    d["risk"]["atr_tp_mult"] = 1.0
    d["risk"]["atr_stop_mult"] = 2.0
    with pytest.raises(ConfigError, match="reward:risk|atr_tp_mult"):
        load_config(_write(tmp_path, d))


def test_bad_direction_rejected(tmp_path):
    d = _valid_dict()
    d["strategy"]["direction"] = "short_only"
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, d))


def test_too_many_instruments_rejected(tmp_path):
    d = _valid_dict()
    d["instruments"] = ["A", "B", "C", "D", "E", "F"]
    with pytest.raises(ConfigError, match="at most 5"):
        load_config(_write(tmp_path, d))


def test_duplicate_alert_channels_rejected(tmp_path):
    d = _valid_dict()
    d["ops"]["alert_channels"] = ["slack", "slack"]
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, d))


def test_non_mapping_yaml_rejected(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text(textwrap.dedent("- just\n- a\n- list\n"))
    with pytest.raises(ConfigError, match="mapping"):
        load_config(p)


def test_missing_file_rejected(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")
