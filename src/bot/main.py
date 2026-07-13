"""Entry point (spec §4.4 wiring, Phase 0 scope).

Two modes, both exercising the Phase 0 exit criterion (§17):

  --check   Validate config + resolve secrets, then exit. This is the real
            startup gate: it fails hard (non-zero) on any bad key, missing
            secret, or env↔credential mismatch, and prints nothing sensitive.

  --demo    Run a *synthetic* event chain through the real ops + persistence
            layers — bar → dq → features_hash → signal → risk → order (state
            machine) → fill → equity snapshot — logging the Appendix D audit
            record and persisting every step, then reconstruct the chain from
            the DB and print it. This is the "log audit of a dummy event chain".

The demo uses fabricated market data and does NOT connect to any broker.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal

from bot.config import ConfigError, load_and_resolve
from bot.db import Database
from bot.domain import (
    TIF,
    Action,
    Bar,
    Fill,
    Order,
    OrderState,
    OrderType,
    RiskDecision,
    Side,
    Signal,
    client_order_id,
    features_hash,
)
from bot.oms import assert_transition
from bot.ops import build_audit_record, configure_logging, get_logger
from bot.ops.secrets import SecretsError


def _cmd_check(config_path: str) -> int:
    """Validate config + secrets. The startup gate (§10)."""
    scrubber = configure_logging("INFO")
    log = get_logger("startup")
    try:
        cfg, secrets = load_and_resolve(config_path)
    except (ConfigError, SecretsError) as exc:
        # Note: exception text may reference an env-var name but never a value.
        log.error("startup validation failed", extra={"error": str(exc)})
        return 2
    for value in secrets.sensitive_values():
        scrubber.add(value)
    log.info(
        "config valid",
        extra={
            "env": cfg.env,
            "instruments": cfg.instruments,
            "timeframe": cfg.timeframe,
            "broker": cfg.execution.broker,
            "model_id": cfg.strategy.model_id,
            "alert_channels": cfg.ops.alert_channels,
            # Prove scrubbing works: the account id is redacted in this line.
            "ibkr_account_id": secrets.ibkr_account_id,
        },
    )
    return 0


def _cmd_demo(config_path: str) -> int:
    """Run + audit a synthetic event chain end-to-end (Phase 0 exit criterion)."""
    try:
        cfg, secrets = load_and_resolve(config_path)
    except (ConfigError, SecretsError) as exc:
        print(f"startup validation failed: {exc}", file=sys.stderr)
        return 2

    configure_logging("INFO", secrets.sensitive_values())
    log = get_logger("demo")

    db = Database(cfg.ops.db_path)
    db.initialize()

    instrument = cfg.instruments[0]
    ts = datetime(2026, 7, 10, 14, 35, tzinfo=UTC)

    # 1) Bar (fabricated) + data-quality verdict.
    bar = Bar(
        instrument=instrument,
        tf=cfg.timeframe,
        ts=ts,
        open=Decimal("212.10"),
        high=Decimal("213.00"),
        low=Decimal("211.80"),
        close=Decimal("212.80"),
        volume=Decimal("18340"),
        source="demo",
    )
    dq_passed = _dq_ok(bar)
    db.append_event("BAR", {"instrument": instrument, "close": str(bar.close)}, instrument, ts.isoformat())

    # 2) Features → hash (audit of the exact input vector).
    feats = {"rsi_14": 41.2, "atr_pct": 0.011, "ema_ratio": 1.004}
    fhash = features_hash(feats)

    # 3) Signal.
    signal = Signal(
        ts=ts,
        instrument=instrument,
        action=Action.BUY,
        confidence=0.71,
        model_id=cfg.strategy.model_id,
        features_hash=fhash,
    )

    # 4) Risk decision (synthetic sizing, faithful to §8.1 shape).
    equity = Decimal("100000")
    stop = Decimal("208.60")
    take_profit = Decimal("221.20")
    risk_per_unit = bar.close - stop
    qty = (equity * Decimal(str(cfg.risk.per_trade_risk)) / risk_per_unit).quantize(Decimal("1"))
    heat_after_pct = float((qty * risk_per_unit / equity) * 100)
    risk = RiskDecision(
        approved=signal.confidence >= cfg.strategy.confidence_min and signal.action == Action.BUY,
        qty=qty if signal.confidence >= cfg.strategy.confidence_min else Decimal("0"),
        stop_price=stop,
        take_profit=take_profit,
        reason=f"fixed_fractional r={cfg.risk.per_trade_risk}",
    )
    signal_id = db.insert_signal(signal, risk.approved, risk.qty, risk.reason)
    db.append_event(
        "SIGNAL",
        {"signal_id": signal_id, "action": signal.action.value, "confidence": signal.confidence},
        instrument,
        ts.isoformat(),
    )

    order = None
    if risk.approved and risk.qty > 0:
        # 5) Build order, then drive it through the §9.1 state machine with guards.
        coid = client_order_id(signal_id, instrument, Side.BUY, ts)
        order = Order(
            client_order_id=coid,
            instrument=instrument,
            side=Side.BUY,
            type=OrderType.LIMIT if cfg.execution.entry_order_type == "limit" else OrderType.MARKET,
            tif=TIF(cfg.execution.tif),
            qty=risk.qty,
            state=OrderState.NEW,
            limit_price=bar.close,
            stop_price=stop,
            signal_id=signal_id,
        )
        db.insert_order(order)

        # NEW -> SUBMITTED -> ACCEPTED -> PARTIALLY_FILLED -> FILLED
        for nxt in (
            OrderState.SUBMITTED,
            OrderState.ACCEPTED,
            OrderState.PARTIALLY_FILLED,
            OrderState.FILLED,
        ):
            assert_transition(order.state, nxt)  # raises on any illegal edge
            order = _with_state(order, nxt)
            db.update_order_state(coid, nxt.value, broker_order_id="SIM-0001")
            db.append_event("ORDER", {"client_order_id": coid, "state": nxt.value}, instrument, ts.isoformat())

        # 6) Fill + equity snapshot.
        fill = Fill(
            client_order_id=coid,
            ts=ts,
            qty=risk.qty,
            price=bar.close,
            fee=Decimal("1.00"),
        )
        db.record_fill(fill)
        db.append_event(
            "FILL",
            {"client_order_id": coid, "qty": str(fill.qty), "price": str(fill.price)},
            instrument,
            ts.isoformat(),
        )
        gross = fill.qty * fill.price
        db.insert_equity_point(ts.isoformat(), equity, equity - gross, gross, 1)

    # 7) Appendix D audit record — logged and persisted.
    record = build_audit_record(
        bar=bar,
        dq_passed=dq_passed,
        features_hash=fhash,
        model_id=signal.model_id,
        signal=signal,
        risk=risk,
        order=order,
        regime_active=True,
        regime_passed=True,
        heat_after_pct=round(heat_after_pct, 2),
        latency_ms={"features": 18, "inference": 41, "risk": 2, "submit": 212},
    )
    db.append_event("DECISION", record, instrument, ts.isoformat())
    log.info("decision", extra={"audit": record})

    # 8) Snapshot the state (§4.5) then AUDIT: reconstruct the chain from the DB.
    last_seq = db.append_event("SNAPSHOT_MARKER", {"reason": "demo_end"}, instrument, ts.isoformat())
    db.write_snapshot({"open_positions": 1 if order else 0, "equity": str(equity)}, last_seq)

    chain = db.reconstruct_chain(signal_id)
    log.info("audit reconstruction", extra={"chain_signal_id": signal_id})
    db.close()

    print("\n=== AUDIT: reconstructed decision chain from persisted state ===")
    print(json.dumps(chain, indent=2, default=str))
    print("\n=== Appendix D decision record ===")
    print(json.dumps(record, indent=2, default=str))
    _assert_chain_complete(chain, expect_order=order is not None)
    print("\nOK: config validated and dummy event chain fully reconstructed from the DB.")
    return 0


def _dq_ok(bar: Bar) -> bool:
    """Minimal DQ-2 check (§5.2): low ≤ open,close ≤ high and all positive."""
    return (
        bar.low <= bar.open <= bar.high
        and bar.low <= bar.close <= bar.high
        and bar.low > 0
        and bar.volume >= 0
    )


def _with_state(order: Order, state: OrderState) -> Order:
    from dataclasses import replace

    return replace(order, state=state)


def _assert_chain_complete(chain: dict, expect_order: bool) -> None:
    assert chain["signal"], "signal missing from reconstructed chain"
    if expect_order:
        assert chain["orders"], "expected at least one order in the chain"
        assert chain["orders"][0]["order"]["state"] == "FILLED", "order should be FILLED"
        assert chain["orders"][0]["fills"], "expected at least one fill"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trader", description="AI Trading Bot (Phase 0)")
    parser.add_argument("--config", default="config/paper.yaml", help="path to a YAML config")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="validate config + secrets, then exit")
    mode.add_argument("--demo", action="store_true", help="run + audit a dummy event chain")
    args = parser.parse_args(argv)

    if args.check:
        return _cmd_check(args.config)
    return _cmd_demo(args.config)


if __name__ == "__main__":
    raise SystemExit(main())
