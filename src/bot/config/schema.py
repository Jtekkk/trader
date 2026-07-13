"""Config schema — pydantic models that fail hard (spec §10).

Startup validation rejects unknown keys, missing keys, and out-of-range values.
The environment ↔ credential cross-check (paper/live vs. account) lives in
``loader.py`` because it needs the resolved secrets, not just the YAML.

Every model sets ``extra='forbid'`` so a typo'd or stale key is a hard error,
never a silently ignored setting — a mis-scoped risk limit must never slip
through because someone misspelled it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Timeframe = Literal["1m", "5m", "15m", "30m", "1h", "4h", "1d"]
AlertChannel = Literal["slack", "sms", "discord", "log"]


class _Base(BaseModel):
    # extra='forbid' → unknown keys are hard errors (§10).
    # frozen=True → config is immutable once loaded; nothing mutates limits at runtime.
    model_config = ConfigDict(extra="forbid", frozen=True)


class DataCfg(_Base):
    provider: Literal["ibkr", "polygon"]
    history_provider: Literal["ibkr", "polygon"]
    # A bar is "stale" once its age exceeds staleness_factor × timeframe (DQ-3).
    staleness_factor: float = Field(gt=0)


class StrategyCfg(_Base):
    model_id: str = Field(min_length=1)
    confidence_min: float = Field(ge=0.0, le=1.0)
    direction: Literal["long_only", "long_short"]


class RiskCfg(_Base):
    # Per-trade risk fraction of equity. Spec default 0.5–1.0%; hard sanity ceiling
    # here at 5% so an obviously wrong config (e.g. 0.75 meaning 75%) cannot load.
    per_trade_risk: float = Field(gt=0.0, le=0.05)
    atr_stop_mult: float = Field(gt=0)
    atr_tp_mult: float = Field(gt=0)
    time_stop_bars: int = Field(gt=0)
    max_positions: int = Field(gt=0)
    # No leverage in v1 (§3.2): gross exposure cannot exceed equity.
    max_gross_exposure: float = Field(gt=0.0, le=1.0)
    daily_loss_limit: float = Field(gt=0.0, le=1.0)
    max_drawdown: float = Field(gt=0.0, le=1.0)
    cooldown_losses: int = Field(gt=0)
    order_rate_per_min: int = Field(gt=0)
    # Portfolio heat cap (§8.4): Σ risk-at-stop across open positions.
    portfolio_heat_cap: float = Field(gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _reward_covers_risk(self) -> RiskCfg:
        # Take-profit distance should be at least the stop distance so R:R ≥ 1 (§8.2).
        if self.atr_tp_mult < self.atr_stop_mult:
            raise ValueError(
                f"atr_tp_mult ({self.atr_tp_mult}) must be >= atr_stop_mult "
                f"({self.atr_stop_mult}) to keep reward:risk >= 1"
            )
        return self


class ExecutionCfg(_Base):
    broker: Literal["ibkr"]
    # IB Gateway / TWS connection. These are host coordinates, not secrets.
    # Common ports: TWS paper 7497 / live 7496; Gateway paper 4002 / live 4001.
    ib_host: str = Field(min_length=1)
    ib_port: int = Field(gt=0, lt=65536)
    ib_client_id: int = Field(ge=0)
    entry_order_type: Literal["market", "limit"]
    exit_order_type: Literal["market", "limit"]
    tif: Literal["DAY", "GTC", "IOC"]


class OpsCfg(_Base):
    reconcile_minutes: int = Field(gt=0)
    heartbeat_seconds: int = Field(gt=0)
    alert_channels: list[AlertChannel] = Field(min_length=1)
    # v1 persistence path (SQLite). Postgres/Timescale is a DSN swap later.
    db_path: str = Field(min_length=1)
    # Full state snapshot cadence (§4.5).
    snapshot_minutes: int = Field(default=5, gt=0)

    @model_validator(mode="after")
    def _unique_channels(self) -> OpsCfg:
        if len(set(self.alert_channels)) != len(self.alert_channels):
            raise ValueError("duplicate entries in ops.alert_channels")
        return self


class BotConfig(_Base):
    env: Literal["paper", "live"]
    instruments: list[str] = Field(min_length=1)
    timeframe: Timeframe
    data: DataCfg
    strategy: StrategyCfg
    risk: RiskCfg
    execution: ExecutionCfg
    ops: OpsCfg

    @model_validator(mode="after")
    def _normalize_and_check(self) -> BotConfig:
        seen: set[str] = set()
        cleaned: list[str] = []
        for raw in self.instruments:
            sym = raw.strip().upper()
            if not sym:
                raise ValueError("empty instrument symbol in instruments")
            if sym in seen:
                raise ValueError(f"duplicate instrument: {sym}")
            seen.add(sym)
            cleaned.append(sym)
        # frozen model → mutate via object.__setattr__ during validation only.
        object.__setattr__(self, "instruments", cleaned)

        if len(cleaned) > 5:
            # v1 scope cap (§3.2: start with 1–5 instruments).
            raise ValueError(f"v1 supports at most 5 instruments, got {len(cleaned)}")
        return self
