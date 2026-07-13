"""Decision audit record (spec Appendix D, §FR-MON-01).

One JSON object per bar per instrument — the unit of audit. Every live decision
is reconstructable from this record: input bar → data-quality verdict →
features hash → model → regime gate → signal → risk verdict → order → latency.
The shape here matches Appendix D exactly so downstream tooling and the log
audit can rely on it.
"""

from __future__ import annotations

from decimal import Decimal

from bot.domain import Bar, Order, RiskDecision, Signal


def _num(x: Decimal | float | int | None) -> float | None:
    if x is None:
        return None
    return float(x)


def build_audit_record(
    *,
    bar: Bar,
    dq_passed: bool,
    features_hash: str,
    model_id: str,
    signal: Signal,
    risk: RiskDecision,
    order: Order | None,
    regime_active: bool,
    regime_passed: bool,
    heat_after_pct: float,
    latency_ms: dict[str, int],
) -> dict:
    """Assemble an Appendix D audit record as a plain, JSON-serializable dict."""
    record: dict = {
        "ts": bar.ts.isoformat(),
        "instrument": bar.instrument,
        "bar": {
            "o": _num(bar.open),
            "h": _num(bar.high),
            "l": _num(bar.low),
            "c": _num(bar.close),
            "v": _num(bar.volume),
        },
        "dq": {"passed": dq_passed},
        "features_hash": features_hash,
        "model_id": model_id,
        "regime_gate": {"active": regime_active, "passed": regime_passed},
        "signal": {"action": signal.action.value, "confidence": signal.confidence},
        "risk": {
            "approved": risk.approved,
            "qty": _num(risk.qty),
            "stop": _num(risk.stop_price),
            "tp": _num(risk.take_profit),
            "heat_after_pct": heat_after_pct,
            "reason": risk.reason,
        },
        "order": None,
        "latency_ms": latency_ms,
    }
    if order is not None:
        record["order"] = {
            "client_order_id": order.client_order_id,
            "type": order.type.value.lower(),
            "state": order.state.value,
        }
    return record
