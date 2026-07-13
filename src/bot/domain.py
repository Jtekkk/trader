"""Core domain types (spec §4.3, §9.1).

Frozen dataclasses and enums shared across every module. These are the vocabulary
the whole pipeline speaks: a ``Bar`` becomes a ``Signal`` becomes a
``RiskDecision`` becomes an ``Order`` and ``Fill`` — each an immutable value that
is logged and persisted verbatim for audit.

Money and prices are carried as ``Decimal`` (never float) so that persisted P&L
and fills are exact and reconcilable against the broker.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class Action(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    FLATTEN = "FLATTEN"
    HOLD = "HOLD"


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"


class TIF(StrEnum):
    DAY = "DAY"
    GTC = "GTC"
    IOC = "IOC"


class OrderState(StrEnum):
    """Order lifecycle states (spec §9.1)."""

    NEW = "NEW"
    SUBMITTED = "SUBMITTED"
    ACCEPTED = "ACCEPTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELED = "CANCELED"
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"
    ERROR_UNKNOWN = "ERROR_UNKNOWN"


@dataclass(frozen=True)
class Bar:
    """OHLCV candle; ``ts`` is the bar CLOSE time in UTC (§5.1)."""

    instrument: str
    tf: str
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    source: str
    vwap: Decimal | None = None
    trade_count: int | None = None


@dataclass(frozen=True)
class Signal:
    """Strategy output, pre-risk (spec §4.3)."""

    ts: datetime  # bar close time, UTC
    instrument: str
    action: Action
    confidence: float  # 0..1
    model_id: str  # registry key of the model that produced it
    features_hash: str  # audit: hash of the exact input vector


@dataclass(frozen=True)
class RiskDecision:
    """Risk Manager verdict (spec §4.3). ``approved`` gates order construction."""

    approved: bool
    qty: Decimal  # 0 if vetoed
    stop_price: Decimal | None
    take_profit: Decimal | None
    reason: str  # human-readable audit string


@dataclass(frozen=True)
class Order:
    client_order_id: str  # idempotency key (§9.2)
    instrument: str
    side: Side
    type: OrderType
    tif: TIF
    qty: Decimal
    state: OrderState
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    signal_id: int | None = None
    broker_order_id: str | None = None


@dataclass(frozen=True)
class Fill:
    client_order_id: str
    ts: datetime
    qty: Decimal
    price: Decimal
    fee: Decimal = Decimal("0")


def features_hash(features: dict[str, float]) -> str:
    """Stable hash of a feature vector for audit (§4.3 ``features_hash``).

    Keys are sorted so the hash is order-independent; the exact vector that fed
    the model is therefore reconstructable and comparable across runs.
    """
    canonical = json.dumps(features, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def client_order_id(signal_id: int, instrument: str, side: Side, bar_ts: datetime) -> str:
    """Deterministic idempotency key (spec §9.2).

    Same (signal, instrument, side, bar) → same id, so a retry after a timeout
    queries by this id and never double-submits. Truncated to 32 hex chars to fit
    typical broker client-id limits while staying collision-safe here.
    """
    raw = f"{signal_id}|{instrument}|{side.value}|{bar_ts.isoformat()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
