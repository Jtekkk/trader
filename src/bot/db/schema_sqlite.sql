-- SQLite schema (spec §5.1) — v1 single-instrument / single-box deployment.
-- Mirrors schema_postgres.sql with SQLite-friendly types:
--   TIMESTAMPTZ -> TEXT   (ISO-8601, always UTC — §5.3)
--   NUMERIC     -> TEXT   (Decimal as string — exact money/price, no float drift)
--   BIGSERIAL   -> INTEGER PRIMARY KEY AUTOINCREMENT
--   JSONB       -> TEXT   (JSON string)
-- Prices/quantities/P&L are stored as TEXT and parsed back to Decimal in Python.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS bars (
  instrument   TEXT NOT NULL,
  tf           TEXT NOT NULL,
  ts           TEXT NOT NULL,                  -- bar CLOSE time, UTC ISO-8601
  open  TEXT NOT NULL, high TEXT NOT NULL,
  low   TEXT NOT NULL, close TEXT NOT NULL,
  volume TEXT NOT NULL,
  vwap  TEXT, trade_count INTEGER,
  source TEXT NOT NULL,
  PRIMARY KEY (instrument, tf, ts)
);

CREATE TABLE IF NOT EXISTS signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  instrument TEXT NOT NULL,
  action TEXT NOT NULL, confidence REAL NOT NULL,
  model_id TEXT NOT NULL, features_hash TEXT NOT NULL,
  risk_approved INTEGER NOT NULL,              -- 0/1
  risk_qty TEXT, risk_reason TEXT
);

CREATE TABLE IF NOT EXISTS orders (
  client_order_id TEXT PRIMARY KEY,            -- idempotency key (§9.2)
  broker_order_id TEXT UNIQUE,
  signal_id INTEGER REFERENCES signals(id),
  instrument TEXT NOT NULL, side TEXT NOT NULL,
  type TEXT NOT NULL, tif TEXT NOT NULL,
  qty TEXT NOT NULL, limit_price TEXT, stop_price TEXT,
  state TEXT NOT NULL,                         -- §9.1 state machine
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fills (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_order_id TEXT REFERENCES orders(client_order_id),
  ts TEXT NOT NULL,
  qty TEXT NOT NULL, price TEXT NOT NULL,
  fee TEXT NOT NULL DEFAULT '0'
);

CREATE TABLE IF NOT EXISTS equity_curve (
  ts TEXT PRIMARY KEY,
  equity TEXT NOT NULL, cash TEXT NOT NULL,
  gross_exposure TEXT NOT NULL, open_positions INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS model_registry (
  model_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  train_start TEXT, train_end TEXT,
  feature_set_hash TEXT NOT NULL,
  artifact_path TEXT NOT NULL,
  metrics_json TEXT NOT NULL
);

-- Concurrency & state model (§4.5): append-only event log + periodic snapshots.
CREATE TABLE IF NOT EXISTS event_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  seq INTEGER NOT NULL UNIQUE,                 -- monotonic apply order
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,                          -- SIGNAL|ORDER|FILL|BREAKER|DECISION|...
  instrument TEXT,
  payload TEXT NOT NULL                        -- JSON string
);

CREATE TABLE IF NOT EXISTS snapshots (
  ts TEXT PRIMARY KEY,
  seq INTEGER NOT NULL,                        -- last event seq folded into this snapshot
  state TEXT NOT NULL                          -- JSON string
);

CREATE INDEX IF NOT EXISTS idx_signals_instrument_ts ON signals (instrument, ts);
CREATE INDEX IF NOT EXISTS idx_orders_signal_id ON orders (signal_id);
CREATE INDEX IF NOT EXISTS idx_fills_client_order_id ON fills (client_order_id);
CREATE INDEX IF NOT EXISTS idx_event_log_kind ON event_log (kind);
