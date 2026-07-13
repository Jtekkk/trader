"""Order state machine legality (spec §9.1, FR-OMS-02)."""

from __future__ import annotations

import pytest

from bot.domain import OrderState
from bot.oms.state_machine import (
    TERMINAL,
    IllegalTransition,
    assert_transition,
    can_transition,
    is_terminal,
)


def test_happy_path_transitions_are_legal():
    path = [
        OrderState.NEW,
        OrderState.SUBMITTED,
        OrderState.ACCEPTED,
        OrderState.PARTIALLY_FILLED,
        OrderState.FILLED,
    ]
    for src, dst in zip(path[:-1], path[1:], strict=True):
        assert_transition(src, dst)  # no raise


def test_cancel_path_is_legal():
    assert_transition(OrderState.ACCEPTED, OrderState.CANCEL_REQUESTED)
    assert_transition(OrderState.CANCEL_REQUESTED, OrderState.CANCELED)


def test_illegal_transition_raises():
    with pytest.raises(IllegalTransition):
        assert_transition(OrderState.NEW, OrderState.FILLED)
    with pytest.raises(IllegalTransition):
        assert_transition(OrderState.FILLED, OrderState.SUBMITTED)


def test_terminal_states_have_no_successors():
    for state in TERMINAL:
        assert is_terminal(state)
        for other in OrderState:
            assert not can_transition(state, other)


def test_error_unknown_resolves_only_via_reconcile_targets():
    # ERROR_UNKNOWN can resolve to any settled state, but not back to NEW/SUBMITTED.
    assert can_transition(OrderState.ERROR_UNKNOWN, OrderState.FILLED)
    assert can_transition(OrderState.ERROR_UNKNOWN, OrderState.CANCELED)
    assert not can_transition(OrderState.ERROR_UNKNOWN, OrderState.NEW)
    assert not can_transition(OrderState.ERROR_UNKNOWN, OrderState.SUBMITTED)
