# AI Trading Bot

Event-driven, risk-gated execution loop that turns a backtested strategy into a
live, supervised trading system. This repository implements the design in
`ai_trading_bot_spec_v0.3.md`.

**Stack locked for this build (§3.4):** Equities · **Interactive Brokers** (paper
via IB Gateway/TWS) · timeframe configurable · start with 1–5 instruments.

> Not investment advice. Any strategy must be validated in backtest and paper
> trading before touching real capital (spec §19).

---

## Status — Phase 0: Foundations ✅

Per the roadmap (spec §17), Phase 0 delivers the base everything else builds on:

| Phase 0 deliverable | Where |
|---|---|
| Repo layout | this tree (Appendix A) |
| Config schema — fails hard (§10) | `src/bot/config/` + `config/*.yaml` |
| Secrets handling — env only, scrubbed (§11) | `src/bot/ops/secrets.py`, `logging.py` |
| DB schema + persistence (§5.1, §4.5) | `src/bot/db/` |
| Structured logging + audit record (§FR-MON-01, Appendix D) | `src/bot/ops/` |

**Exit criterion (§17):** *config validation + log audit of a dummy event chain.*
Demonstrated by `python -m bot.main --demo` and covered by
`tests/integration/test_demo_chain.py`.

Later phases (data, backtester, strategy, risk, OMS, monitoring) have package
stubs with the interface Protocols (§4.3) in place but no logic yet.

---

## Layout (Appendix A)

```
trader/
├── pyproject.toml            # pinned deps, ruff/pytest config
├── config/
│   ├── paper.yaml            # equities / IBKR paper config
│   └── live.yaml             # redacted template — real live config never on dev (§11)
├── src/bot/
│   ├── config/              # pydantic schema + loader (fails hard, §10)
│   ├── domain.py            # core types: Bar, Signal, RiskDecision, Order, Fill, enums (§4.3)
│   ├── interfaces.py        # DataFeed/Strategy/RiskManager/Broker Protocols (§4.3)
│   ├── db/                  # DDL (SQLite v1 + Postgres ref) + persistence (§5.1, §4.5)
│   ├── ops/                 # structured logging, secret scrubber, secrets, audit record
│   ├── oms/                 # order state machine (§9.1)
│   ├── data/ features/ strategy/ risk/ portfolio/ backtest/   # stubs for later phases
│   └── main.py              # config check + dummy event-chain demo
├── research/                # notebooks; may import src/, never the reverse
├── models/                  # registry artifacts (gitignored)
├── tests/                   # unit / integration / property / leakage / replay / chaos
└── deploy/                  # docker-compose, runbook
```

Hard rule (Appendix A): `research/` may import `src/`, never the reverse.

Note on layout: the spec's Appendix A places `schema.py` under `config/`. Here
the pydantic **schema is code** and lives in `src/bot/config/schema.py`, while
`config/` holds the YAML **data** files. This keeps all importable code under
`src/` and avoids a top-level `config` package name clash.

---

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"

# 1) Validate a config file + required secrets (this is the startup gate, §10)
export IBKR_ACCOUNT_ID=DU1234567          # paper accounts start with "DU"
export SLACK_WEBHOOK_URL=https://hooks.slack.example/xxx
export TWILIO_ACCOUNT_SID=... TWILIO_AUTH_TOKEN=... TWILIO_FROM_NUMBER=+1... ALERT_SMS_TO=+1...
python -m bot.main --config config/paper.yaml --check

# 2) Run the dummy event chain and audit it end-to-end (Phase 0 exit criterion)
python -m bot.main --config config/paper.yaml --demo

# tests
pytest
ruff check .
```

### Environment ↔ credentials guard (§10)

Startup **fails hard** if the environment and the credentials disagree. For
IBKR this is concrete: paper accounts are `DU…`, live accounts are `U…`.

- `env: paper` + a non-`DU` account → refuse to start.
- `env: live` + a `DU` account → refuse to start.

The same loader also refuses on unknown/missing config keys and missing secrets
for any enabled alert channel or data provider.

### Secrets (§11)

Secrets come from environment variables (or a secrets manager) **only** — never
from code, committed config, or logs. Required variables depend on the config:

| When | Required env vars |
|---|---|
| always | `IBKR_ACCOUNT_ID` |
| `ops.alert_channels` includes `slack` | `SLACK_WEBHOOK_URL` |
| `ops.alert_channels` includes `sms` | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `ALERT_SMS_TO` |
| `ops.alert_channels` includes `discord` | `DISCORD_WEBHOOK_URL` |
| `data.provider`/`history_provider` is `polygon` | `POLYGON_API_KEY` |

Every resolved secret value is registered with the log scrubber, so it is
redacted (`***REDACTED***`) if it ever reaches a log line.

---

## Persistence model (§4.5)

State is an **append-only event log + periodic snapshot**. Every state-changing
event (signal, order transition, fill, breaker trip, decision) is appended as it
happens; a full snapshot is written every N minutes and on clean shutdown.
Crash recovery = load latest snapshot → replay later events → reconcile vs.
broker. v1 uses SQLite (`src/bot/db/schema_sqlite.sql`); the Postgres/TimescaleDB
DDL (`schema_postgres.sql`) mirrors §5.1 for when the system scales up.
