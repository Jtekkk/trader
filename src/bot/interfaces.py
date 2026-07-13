"""Module interface contracts (spec §4.3).

Interfaces are the spec; implementations are swappable (design principle #1).
These Protocols are defined in Phase 0 so later phases implement against a fixed
contract. They are intentionally import-light — pure typing surface, no logic.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from bot.domain import Bar, Fill, Order, Signal


@runtime_checkable
class DataFeed(Protocol):
    def history(self, symbol: str, tf: str, start: datetime, end: datetime) -> Any:
        """Return historical bars for a symbol/timeframe/range (a DataFrame)."""
        ...

    async def subscribe(
        self,
        symbols: list[str],
        on_bar: Callable[[Bar], Awaitable[None]],
    ) -> None:
        """Stream live bars, invoking ``on_bar`` per closed bar."""
        ...


@runtime_checkable
class Strategy(Protocol):
    def on_bar(self, ctx: Any) -> Signal:
        """Produce a pre-risk ``Signal`` from a market context."""
        ...


@runtime_checkable
class RiskManager(Protocol):
    def evaluate(self, sig: Signal, pf: Any) -> Any:
        """Return a ``RiskDecision`` — size or veto (§8)."""
        ...


@runtime_checkable
class Broker(Protocol):
    async def submit(self, order: Order) -> Any:
        """Submit an order; return an ack."""
        ...

    async def cancel(self, order_id: str) -> None: ...

    async def positions(self) -> list[Any]: ...

    async def account(self) -> Any: ...


@runtime_checkable
class OrderStore(Protocol):
    """Persistence contract for the OMS/portfolio (implemented by ``bot.db``)."""

    def insert_order(self, order: Order) -> None: ...

    def record_fill(self, fill: Fill) -> None: ...
