-- PostgreSQL + TimescaleDB schema (spec §5.1) — REFERENCE.
-- v1 runs on SQLite (schema_sqlite.sql); this DDL is the target when the system
-- scales to a Postgres/Timescale deployment. Kept in sync with §5.1 so the
-- migration is a DSN swap plus hypertable creation, not a redesign.

CREATE TABLE IF NOT EXISTS bars (
  instrument   TEXT        NOT NULL,
  tf           TEXT        NOT NULL,          -- '1m','5m','1h','1d'
  ts           TIMESTAMPTZ NOT NULL,          -- bar CLOSE time, UTC
  open  NUMERIC NOT NULL, high NUMERIC NOT NULL,
  low   NUMERIC NOT NULL, close NUMERIC NOT NULL,
  volume NUMERIC NOT NULL,
  vwap  NUMERIC, trade_count INT,
  source TEXT NOT NULL,
  PRIMARY KEY (instrument, tf, ts)
);

CREATE TABLE IF NOT EXISTS signals (
  id BIGSERIAL PRIMARY KEY,
  ts TIMESTAMPTZ NOT NULL,
  instrument TEXT NOT NULL,
  action TEXT NOT NULL, confidence REAL NOT NULL,
  model_id TEXT NOT NULL, features_hash TEXT NOT NULL,
  risk_approved BOOL NOT NULL, risk_qty NUMERIC, risk_reason TEXT
);

CREATE TABLE IF NOT EXISTS orders (
  client_order_id TEXT PRIMARY KEY,            -- idempotency key (§9.2)
  broker_order_id TEXT UNIQUE,
  signal_id BIGINT REFERENCES signals(id),
  instrument TEXT NOT NULL, side TEXT NOT NULL,
  type TEXT NOT NULL, tif TEXT NOT NULL,
  qty NUMERIC NOT NULL, limit_price NUMERIC, stop_price NUMERIC,
  state TEXT NOT NULL,                         -- §9.1 state machine
  created_at TIMESTAMPTZ NOT NULL, updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS fills (
  id BIGSERIAL PRIMARY KEY,
  client_order_id TEXT REFERENCES orders(client_order_id),
  ts TIMESTAMPTZ NOT NULL,
  qty NUMERIC NOT NULL, price NUMERIC NOT NULL,
  fee NUMERIC NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS equity_curve (
  ts TIMESTAMPTZ PRIMARY KEY,
  equity NUMERIC NOT NULL, cash NUMERIC NOT NULL,
  gross_exposure NUMERIC NOT NULL, open_positions INT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_registry (
  model_id TEXT PRIMARY KEY,                   -- e.g. 'xgb_v3_2026-07-01'
  created_at TIMESTAMPTZ NOT NULL,
  train_start TIMESTAMPTZ, train_end TIMESTAMPTZ,
  feature_set_hash TEXT NOT NULL,
  artifact_path TEXT NOT NULL,                 -- serialized model file
  metrics_json JSONB NOT NULL                  -- OOS Sharpe, hit rate, etc.
);

-- Concurrency & state model (§4.5): append-only event log + periodic snapshots.
CREATE TABLE IF NOT EXISTS event_log (
  id BIGSERIAL PRIMARY KEY,
  seq BIGINT NOT NULL UNIQUE,                  -- monotonic apply order
  ts TIMESTAMPTZ NOT NULL,
  kind TEXT NOT NULL,                          -- SIGNAL|ORDER|FILL|BREAKER|DECISION|...
  instrument TEXT,
  payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
  ts TIMESTAMPTZ PRIMARY KEY,
  seq BIGINT NOT NULL,                         -- last event seq folded into this snapshot
  state JSONB NOT NULL
);
