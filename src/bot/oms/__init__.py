"""OMS / execution. Phase 0 ships the order state machine (§9.1); broker
adapters, idempotent submission, and reconciliation land in Phase 5."""

from bot.oms.state_machine import (
    IllegalTransition,
    assert_transition,
    can_transition,
    is_terminal,
)

__all__ = ["IllegalTransition", "assert_transition", "can_transition", "is_terminal"]
