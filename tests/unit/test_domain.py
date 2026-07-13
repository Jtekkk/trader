"""Domain helpers: deterministic ids + stable feature hash (spec §4.3, §9.2)."""

from __future__ import annotations

from datetime import UTC, datetime

from bot.domain import Side, client_order_id, features_hash


def test_features_hash_is_order_independent():
    a = features_hash({"rsi": 40.0, "atr": 0.01})
    b = features_hash({"atr": 0.01, "rsi": 40.0})
    assert a == b


def test_features_hash_changes_with_values():
    a = features_hash({"rsi": 40.0})
    b = features_hash({"rsi": 41.0})
    assert a != b


def test_client_order_id_is_deterministic():
    ts = datetime(2026, 7, 10, 14, 35, tzinfo=UTC)
    a = client_order_id(7, "AAPL", Side.BUY, ts)
    b = client_order_id(7, "AAPL", Side.BUY, ts)
    assert a == b
    assert len(a) == 32


def test_client_order_id_varies_by_input():
    ts = datetime(2026, 7, 10, 14, 35, tzinfo=UTC)
    base = client_order_id(7, "AAPL", Side.BUY, ts)
    assert base != client_order_id(8, "AAPL", Side.BUY, ts)
    assert base != client_order_id(7, "MSFT", Side.BUY, ts)
    assert base != client_order_id(7, "AAPL", Side.SELL, ts)
