"""Order state machine (spec §9.1).

Encodes the legal transition graph and a guard that raises on any illegal
transition (FR-OMS-02). ``ERROR_UNKNOWN`` is deliberately resolvable to several
states because it is settled only by querying the broker during reconciliation
(§9.3) — never by blind resubmission.
"""

from __future__ import annotations

from bot.domain import OrderState

# Terminal states have no outgoing transitions.
TERMINAL: frozenset[OrderState] = frozenset(
    {OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED, OrderState.EXPIRED}
)

# Legal transitions per the §9.1 diagram.
_LEGAL: dict[OrderState, frozenset[OrderState]] = {
    OrderState.NEW: frozenset(
        {OrderState.SUBMITTED, OrderState.REJECTED, OrderState.ERROR_UNKNOWN}
    ),
    OrderState.SUBMITTED: frozenset(
        {
            OrderState.ACCEPTED,
            OrderState.REJECTED,
            OrderState.CANCEL_REQUESTED,
            OrderState.ERROR_UNKNOWN,
        }
    ),
    OrderState.ACCEPTED: frozenset(
        {
            OrderState.PARTIALLY_FILLED,
            OrderState.FILLED,
            OrderState.CANCEL_REQUESTED,
            OrderState.EXPIRED,
            OrderState.ERROR_UNKNOWN,
        }
    ),
    OrderState.PARTIALLY_FILLED: frozenset(
        {
            OrderState.PARTIALLY_FILLED,  # further partials
            OrderState.FILLED,
            OrderState.CANCEL_REQUESTED,
            OrderState.EXPIRED,
            OrderState.ERROR_UNKNOWN,
        }
    ),
    OrderState.CANCEL_REQUESTED: frozenset(
        {
            OrderState.CANCELED,
            OrderState.FILLED,  # race: fill can beat the cancel
            OrderState.PARTIALLY_FILLED,
            OrderState.ERROR_UNKNOWN,
        }
    ),
    # Resolved only by reconciliation against the broker (§9.3).
    OrderState.ERROR_UNKNOWN: frozenset(
        {
            OrderState.ACCEPTED,
            OrderState.PARTIALLY_FILLED,
            OrderState.FILLED,
            OrderState.CANCELED,
            OrderState.REJECTED,
            OrderState.EXPIRED,
        }
    ),
    OrderState.FILLED: frozenset(),
    OrderState.CANCELED: frozenset(),
    OrderState.REJECTED: frozenset(),
    OrderState.EXPIRED: frozenset(),
}


class IllegalTransition(Exception):
    """Raised (and alerted) when an order is moved along an illegal edge (§9.1)."""


def is_terminal(state: OrderState) -> bool:
    return state in TERMINAL


def can_transition(src: OrderState, dst: OrderState) -> bool:
    return dst in _LEGAL.get(src, frozenset())


def assert_transition(src: OrderState, dst: OrderState) -> None:
    if not can_transition(src, dst):
        raise IllegalTransition(f"illegal order transition: {src.value} -> {dst.value}")
