# Runbook (spec §15.2)

Minimum operational procedures. Expand as phases land. During the paper soak the
operator must be reachable for the first live sessions (Appendix B).

## Start / stop / upgrade

**Start (paper):**
1. Ensure IB Gateway/TWS is running and logged into the **paper** account (`DU…`).
2. Export required secrets (see README → Secrets). At minimum `IBKR_ACCOUNT_ID`.
3. Validate before starting: `python -m bot.main --config config/paper.yaml --check`
   → exit 0 means config + secrets + env↔credential checks all pass.
4. `docker compose up -d bot postgres redis`

**Drain / stop (graceful):**
1. Stop new entries (kill switch → "halt entries" once implemented).
2. Wait for flat, or explicitly accept carrying open positions.
3. `docker compose stop bot`. Broker-side resting stops protect any open position
   while the bot is down (§8.2).

**Upgrade:** build new image → `--check` new config → `docker compose up -d bot`.
A red reference backtest blocks the release (§14).

## Kill switch + re-arm (§8.3, FR-MON-05)

- Trigger: remote kill switch → **flatten all + halt**, target ≤ 5 s.
- Max-drawdown breach (−15% from peak) trips it automatically and requires a
  **manual re-arm** after post-mortem.
- Re-arm checklist: reconcile clean → limits reviewed → operator ack logged.

## Reconciliation mismatch (§9.3)

Broker is the source of truth. On mismatch the bot halts new entries and raises
SEV1. Operator: pull broker positions/orders/cash, compare to local, adopt broker
state for positions, ack any unexplained orders, then resume.

## Broker outage with open positions (§13 #2)

Halt entries, keep polling. If positions are open and the outage is prolonged,
manually hedge/flatten via the IBKR UII/mobile. Broker-side stops remain live.

## Model promotion (§7.5)

Challenger paper-trades in shadow mode (signals logged, not executed) ≥ 2 weeks
and must beat the incumbent out-of-sample before it replaces it in the registry.

## Rollback

One command returns the system to paper mode (Appendix B): point the compose
`bot` service back at `config/paper.yaml` and restart.
