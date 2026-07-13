"""Appendix D audit record shape."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from bot.domain import (
    TIF,
    Action,
    Bar,
    Order,
    OrderState,
    OrderType,
    RiskDecision,
    Side,
    Signal,
)
from bot.ops.audit import build_audit_record


def _record(order):
    ts = datetime(2026, 7, 10, 14, 35, tzinfo=UTC)
    bar = Bar("BTC/USDT" if False else "AAPL", "5m", ts, Decimal("212.1"), Decimal("213"),
              Decimal("211.8"), Decimal("212.8"), Decimal("18340"), "demo")
    sig = Signal(ts, "AAPL", Action.BUY, 0.71, "logreg_v1", "a91f3c")
    risk = RiskDecision(True, Decimal("42"), Decimal("208.6"), Decimal("221.2"), "fixed_fractional")
    return build_audit_record(
        bar=bar, dq_passed=True, features_hash="a91f3c", model_id="logreg_v1",
        signal=sig, risk=risk, order=order, regime_active=True, regime_passed=True,
        heat_after_pct=1.9, latency_ms={"features": 18, "inference": 41, "risk": 2, "submit": 212},
    )


def test_record_has_all_appendix_d_keys():
    order = Order("c9d2e1", "AAPL", Side.BUY, OrderType.LIMIT, TIF.DAY, Decimal("42"),
                  OrderState.SUBMITTED, limit_price=Decimal("212.8"))
    rec = _record(order)
    assert set(rec) == {
        "ts", "instrument", "bar", "dq", "features_hash", "model_id",
        "regime_gate", "signal", "risk", "order", "latency_ms",
    }
    assert set(rec["bar"]) == {"o", "h", "l", "c", "v"}
    assert rec["regime_gate"] == {"active": True, "passed": True}
    assert rec["signal"] == {"action": "BUY", "confidence": 0.71}
    assert rec["risk"]["approved"] is True
    assert rec["risk"]["heat_after_pct"] == 1.9
    assert rec["order"] == {"client_order_id": "c9d2e1", "type": "limit", "state": "SUBMITTED"}


def test_record_order_null_when_vetoed():
    rec = _record(None)
    assert rec["order"] is None


def test_record_is_json_serializable():
    import json

    order = Order("c9d2e1", "AAPL", Side.BUY, OrderType.MARKET, TIF.DAY, Decimal("42"),
                  OrderState.FILLED)
    json.dumps(_record(order))  # must not raise
