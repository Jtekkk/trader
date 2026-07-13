"""SQLite persistence for v1 (spec §5.1, §4.5).

Implements the append-only **event log + snapshot** state model. Every
state-changing event is appended with a monotonic ``seq``; a full snapshot is
written periodically and on clean shutdown. Crash recovery loads the latest
snapshot then replays events after it (§4.5).

Money/price/qty are stored as TEXT and round-tripped through ``Decimal`` so
persisted values are exact and reconcilable against the broker.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from bot.domain import Fill, Order, Signal

_SCHEMA_PATH = Path(__file__).with_name("schema_sqlite.sql")


def _num(x: Decimal | float | int | str | None) -> str | None:
    """Normalize a numeric to a canonical Decimal string for storage."""
    if x is None:
        return None
    return str(Decimal(str(x)))


def _dec(x: str | None) -> Decimal | None:
    return None if x is None else Decimal(x)


def _utcnow_iso() -> str:
    return datetime.now(tz=UTC).isoformat()


class Database:
    """Thin, single-writer persistence layer over SQLite.

    Single-writer matches the concurrency model (§4.5): one event loop owns all
    mutation. No connection pooling or threading here by design.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._conn: sqlite3.Connection | None = None

    # -- lifecycle ---------------------------------------------------------

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            self._conn = conn
        return self._conn

    def initialize(self) -> None:
        """Create all tables (idempotent)."""
        conn = self.connect()
        conn.executescript(_SCHEMA_PATH.read_text())
        conn.commit()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> Database:
        self.initialize()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- event log (§4.5) --------------------------------------------------

    def _next_seq(self, conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM event_log").fetchone()
        return int(row["n"])

    def append_event(
        self,
        kind: str,
        payload: Mapping[str, object],
        instrument: str | None = None,
        ts: str | None = None,
    ) -> int:
        """Append a state-changing event; returns its monotonic ``seq``."""
        conn = self.connect()
        seq = self._next_seq(conn)
        conn.execute(
            "INSERT INTO event_log (seq, ts, kind, instrument, payload) VALUES (?, ?, ?, ?, ?)",
            (seq, ts or _utcnow_iso(), kind, instrument, json.dumps(payload, default=str)),
        )
        conn.commit()
        return seq

    def events_since(self, seq: int) -> list[dict]:
        conn = self.connect()
        rows = conn.execute(
            "SELECT seq, ts, kind, instrument, payload FROM event_log "
            "WHERE seq > ? ORDER BY seq",
            (seq,),
        ).fetchall()
        return [
            {
                "seq": r["seq"],
                "ts": r["ts"],
                "kind": r["kind"],
                "instrument": r["instrument"],
                "payload": json.loads(r["payload"]),
            }
            for r in rows
        ]

    # -- snapshots (§4.5) --------------------------------------------------

    def write_snapshot(self, state: Mapping[str, object], seq: int, ts: str | None = None) -> None:
        conn = self.connect()
        conn.execute(
            "INSERT OR REPLACE INTO snapshots (ts, seq, state) VALUES (?, ?, ?)",
            (ts or _utcnow_iso(), seq, json.dumps(state, default=str)),
        )
        conn.commit()

    def latest_snapshot(self) -> dict | None:
        conn = self.connect()
        row = conn.execute(
            "SELECT ts, seq, state FROM snapshots ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return {"ts": row["ts"], "seq": row["seq"], "state": json.loads(row["state"])}

    # -- structured tables (§5.1) -----------------------------------------

    def insert_signal(self, sig: Signal, risk_approved: bool, risk_qty, risk_reason: str) -> int:
        conn = self.connect()
        cur = conn.execute(
            "INSERT INTO signals "
            "(ts, instrument, action, confidence, model_id, features_hash, "
            " risk_approved, risk_qty, risk_reason) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                sig.ts.isoformat(),
                sig.instrument,
                sig.action.value,
                float(sig.confidence),
                sig.model_id,
                sig.features_hash,
                1 if risk_approved else 0,
                _num(risk_qty),
                risk_reason,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)

    def insert_order(self, order: Order) -> None:
        conn = self.connect()
        now = _utcnow_iso()
        conn.execute(
            "INSERT INTO orders "
            "(client_order_id, broker_order_id, signal_id, instrument, side, type, tif, "
            " qty, limit_price, stop_price, state, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                order.client_order_id,
                order.broker_order_id,
                order.signal_id,
                order.instrument,
                order.side.value,
                order.type.value,
                order.tif.value,
                _num(order.qty),
                _num(order.limit_price),
                _num(order.stop_price),
                order.state.value,
                now,
                now,
            ),
        )
        conn.commit()

    def update_order_state(
        self, client_order_id: str, state: str, broker_order_id: str | None = None
    ) -> None:
        conn = self.connect()
        if broker_order_id is not None:
            conn.execute(
                "UPDATE orders SET state = ?, broker_order_id = ?, updated_at = ? "
                "WHERE client_order_id = ?",
                (state, broker_order_id, _utcnow_iso(), client_order_id),
            )
        else:
            conn.execute(
                "UPDATE orders SET state = ?, updated_at = ? WHERE client_order_id = ?",
                (state, _utcnow_iso(), client_order_id),
            )
        conn.commit()

    def record_fill(self, fill: Fill) -> int:
        conn = self.connect()
        cur = conn.execute(
            "INSERT INTO fills (client_order_id, ts, qty, price, fee) VALUES (?, ?, ?, ?, ?)",
            (
                fill.client_order_id,
                fill.ts.isoformat(),
                _num(fill.qty),
                _num(fill.price),
                _num(fill.fee),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)

    def insert_equity_point(
        self, ts: str, equity, cash, gross_exposure, open_positions: int
    ) -> None:
        conn = self.connect()
        conn.execute(
            "INSERT OR REPLACE INTO equity_curve "
            "(ts, equity, cash, gross_exposure, open_positions) VALUES (?, ?, ?, ?, ?)",
            (ts, _num(equity), _num(cash), _num(gross_exposure), int(open_positions)),
        )
        conn.commit()

    # -- audit reconstruction (Phase 0 exit criterion) ---------------------

    def reconstruct_chain(self, signal_id: int) -> dict:
        """Rebuild signal → order(s) → fill(s) for one decision, from the DB.

        This is the "log audit of a dummy event chain" the Phase 0 exit criterion
        (§17) requires: given a signal id, every downstream artifact is recovered
        purely from persisted state (design principle #5, auditable).
        """
        conn = self.connect()
        sig = conn.execute("SELECT * FROM signals WHERE id = ?", (signal_id,)).fetchone()
        if sig is None:
            raise KeyError(f"no signal with id {signal_id}")
        orders = conn.execute(
            "SELECT * FROM orders WHERE signal_id = ? ORDER BY created_at", (signal_id,)
        ).fetchall()
        chain: dict = {
            "signal": dict(sig),
            "orders": [],
        }
        for o in orders:
            fills = conn.execute(
                "SELECT * FROM fills WHERE client_order_id = ? ORDER BY ts",
                (o["client_order_id"],),
            ).fetchall()
            chain["orders"].append({"order": dict(o), "fills": [dict(f) for f in fills]})
        return chain
