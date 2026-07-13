"""Persistence: event log, snapshots, structured tables, reconstruction (§5.1, §4.5)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from bot.db import Database
from bot.domain import (
    TIF,
    Action,
    Fill,
    Order,
    OrderState,
    OrderType,
    Side,
    Signal,
)


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    d.initialize()
    yield d
    d.close()


def test_initialize_creates_tables(db):
    conn = db.connect()
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"bars", "signals", "orders", "fills", "equity_curve", "event_log", "snapshots"} <= names


def test_event_seq_is_monotonic(db):
    s1 = db.append_event("BAR", {"x": 1})
    s2 = db.append_event("SIGNAL", {"x": 2})
    s3 = db.append_event("FILL", {"x": 3})
    assert [s1, s2, s3] == [1, 2, 3]
    assert [e["seq"] for e in db.events_since(0)] == [1, 2, 3]
    assert [e["seq"] for e in db.events_since(2)] == [3]


def test_snapshot_roundtrip(db):
    db.append_event("BAR", {"x": 1})
    seq = db.append_event("SIGNAL", {"x": 2})
    db.write_snapshot({"equity": "100000", "positions": 1}, seq)
    snap = db.latest_snapshot()
    assert snap is not None
    assert snap["seq"] == seq
    assert snap["state"]["equity"] == "100000"


def _mk_signal():
    ts = datetime(2026, 7, 10, 14, 35, tzinfo=UTC)
    return Signal(ts=ts, instrument="AAPL", action=Action.BUY, confidence=0.71,
                  model_id="logreg_v1", features_hash="abc123")


def test_signal_order_fill_roundtrip_and_reconstruct(db):
    sig = _mk_signal()
    sid = db.insert_signal(sig, risk_approved=True, risk_qty=Decimal("10"), risk_reason="ok")
    assert sid > 0

    order = Order(
        client_order_id="coid-1",
        instrument="AAPL",
        side=Side.BUY,
        type=OrderType.LIMIT,
        tif=TIF.DAY,
        qty=Decimal("10"),
        state=OrderState.NEW,
        limit_price=Decimal("212.80"),
        stop_price=Decimal("208.60"),
        signal_id=sid,
    )
    db.insert_order(order)
    db.update_order_state("coid-1", OrderState.FILLED.value, broker_order_id="B-1")
    db.record_fill(Fill(client_order_id="coid-1", ts=sig.ts, qty=Decimal("10"),
                        price=Decimal("212.80"), fee=Decimal("1.0")))

    chain = db.reconstruct_chain(sid)
    assert chain["signal"]["instrument"] == "AAPL"
    assert len(chain["orders"]) == 1
    assert chain["orders"][0]["order"]["state"] == "FILLED"
    assert chain["orders"][0]["order"]["broker_order_id"] == "B-1"
    assert len(chain["orders"][0]["fills"]) == 1
    assert chain["orders"][0]["fills"][0]["price"] == "212.80"


def test_decimal_precision_preserved(db):
    db.insert_equity_point("2026-07-10T00:00:00+00:00", Decimal("100000.12"),
                           Decimal("50000.34"), Decimal("49999.78"), 2)
    conn = db.connect()
    row = conn.execute("SELECT * FROM equity_curve").fetchone()
    # Stored as TEXT — exact, no float rounding.
    assert row["equity"] == "100000.12"
    assert row["cash"] == "50000.34"


def test_reconstruct_missing_signal_raises(db):
    with pytest.raises(KeyError):
        db.reconstruct_chain(999)
