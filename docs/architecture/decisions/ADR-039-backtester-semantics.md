# ADR-039: Backtester semantics under Vietnamese market rules

**Status:** Proposed (Lead, 2026-12-08; awaiting QA + QC review) · **Date:** 2026-12-08 · **Phase:** Sprint 12 (Phase 8)

## Context

Phase 8 opened on 2026-12-08 (`docs/roadmap/sprint-12-13-plan.md`). Phase 7 measures a
signal with close-to-close labels (`forward_returns`, ADR-034/036). It says nothing about
whether a portfolio could have been traded. A backtest has to decide every place a naive
replay lies about Vietnam: band limits, locked limits, lots, T+2 and costs.

What exists:
- `Backtester`, `Strategy` and `PortfolioConstructor` protocols (`research/protocols.py`);
- `TopQuantile` (`strategies/portfolio.py`);
- `CostModel` (`analytics/calibration.py`, ADR-037);
- the labelled dataset, adjusted only (ADR-034);
- U9 runs with `trial_index`, `trial_count` and `reproduce_run`;
- the research job queue (11.5).

The window is about 24 monthly rebalances of at most 30 names (ADR-033 §5). A backtest on it
tests the **machinery**, not a strategy.

## Decision

**v1 replays a long-only, unlevered strategy over one canonical dataset build, as a queued job.
It fills market-on-open orders under the rules below and records each run as a counted U9
trial.** The rules:

1. **Event order.** The signal is computed at the close of rebalance session t, through the
   harness (ADR-035), so it sees nothing after t. Orders fill at the **open of t+1**, the next
   session in the dataset. A strategy that reads a bar after t is refused by the harness.
   Daily bars carry no intraday path, so a fill at the open is the only price the replay can
   claim was available.
2. **T+2.**
   - A share bought at fill session f is sellable from session f+2.
   - Sale proceeds from session f settle at f+2.
   - Buys that need unsettled proceeds are deferred to the open of f+2, with the same target
     quantities re-checked against that bar's rules.
   - A buy that settled cash covers fills at f.
   **Open point:** if current rules let unsettled sale proceeds fund a same-day buy, this rule
   is stricter than the market. QA + QC verifies the rule (with the legal research seat if
   needed) before Accepted.
3. **Lots.**
   - v1 trades HOSE names only (VN30). Another venue is refused, not approximated.
   - Quantity is floored to 100 shares; the remainder stays cash.
   - There are no odd lots.
4. **Bands and locked limits.**
   - The fill price is the open, which is a printed price, so it is always inside the band.
   - The band rule therefore reduces to a lock rule. A **buy does not fill when the open is at
     the ceiling**, and a **sell does not fill when the open is at the floor**.
   - The lock is judged on **raw** prices, because bands and ticks apply to traded prices.
     The dataset's bars are adjusted, and `bars.parquet` carries each bar's `price_factor`.
     The Python reader must expose it (today it drops it), and raw = adjusted / `price_factor`.
   - "At" means within one tick of the band edge. The band is the reference × (1 ± `PriceLimit`),
     rounded with the `TickSchedule` rule the inspector uses. The reference is the previous
     raw close, or the restated reference on an ex-date (ADR-014).
   - QA + QC found this in review (B1, 2026-12-08). Adjusted prices would test the wrong number
     before every ex-date and pick the wrong tick band.
   - A day that opens inside the band fills, even if it later closes at the limit. Daily bars
     cannot say more, and the trade log flags such days.
5. **Costs.** One cost model in the system: ADR-037's `CostModel`, split per leg.
   - A buy pays `buy_fee + spread/2 + slippage` on its notional.
   - A sell pays `sell_fee + sell_tax + spread/2 + slippage`.
   - The two legs sum to `round_trip`.
   - A run with any cost figure `None` is refused, not defaulted.
6. **Participation cap.**
   - An order fills at most `participation` × the fill bar's volume, in the dataset's adjusted
     shares (consistent with adjusted prices).
   - The unfilled remainder is **dropped**, not carried; the next rebalance re-targets.
   - Turnover is not used: CafeF reports none.
7. **Corporate actions.**
   - Holdings are valued on the adjusted series only. Its factors already carry splits,
     bonuses and cash dividends (ADR-014), so **no dividend is credited**. That avoids a double
     count.
   - Quantities are in adjusted shares. `shortcut:` lot flooring on adjusted shares
     approximates real lots across an ex-date. Upgrade to a raw-share ledger with
     entitlements if a report needs exact lots.
8. **Universe exits.**
   - A held name that leaves the universe is sold at the open of the session after its last
     member session, under rules 4–6.
   - If the dataset has no such bar, the position is closed at its last member close, net of
     sell costs, and flagged in the trade log.
   - A sale blocked by rule 4 retries at each following open while bars exist.
9. **Portfolio.**
   - Rebalance sessions are the dataset's.
   - Target weights come from a `PortfolioConstructor`; they are non-negative and sum to at
     most 1.
   - Cash earns 0.
   - `initial_capital` (VND) is a parameter, because lots make results depend on it.
   - Equity is marked at each session's close.
10. **Output and recording.**
    - Each run is a U9 trial in its own experiment, with strategy `backtest` and every
      parameter in `params`: the strategy, constructor, costs, participation and
      `initial_capital`. A changed cost or cap is therefore a new trial.
    - Artifacts are the daily equity curve, the trade log and the **per-period returns**
      (rebalance to rebalance). Sprint 13's PBO needs the per-period returns for every trial.
    - The run records the dataset's content hash. `reproduce_run` must give an identical
      equity curve.
    - The job reads one canonical dataset build only, never the live DB.

**Reconciliation.** With costs 0, no lock rule, no lots, no cap and no T+2, the per-period
returns equal an **open-to-open** twin of `forward_returns` on the same rebalances, to 1e-12.
The twin is a test helper. `forward_returns` itself is close-to-close, and rule 1 is why the two
differ.

## Alternatives

- **Fill at the close of t.** It trades on the price the signal already saw. Rejected.
- **Fill at the VWAP or the close of t+1.** Daily bars have no VWAP, and the close is later
  than needed. The open is the earliest honest price. Rejected.
- **Carry unfilled remainders.** It adds a pending-order book for a monthly strategy. Dropped
  instead, and stated.
- **Credit cash dividends on raw holdings.** This needs a raw-share ledger and entitlements;
  the adjusted series already carries them. Rejected for v1.
- **Short selling or leverage.** These are not generally available to retail in Vietnam.
  Out of scope.

## Consequences

- Each rule gets a hand-computed test and a mutant that breaks it (the plan's acceptance table).
  QA + QC writes them, with invented numbers only, after this ADR is Accepted.
- Value strategies over the current window read no vendor line (ADR-038, fetch dating). The
  first real backtest uses the price features, and the report says why.
- Every Phase 8 result on this window is exploratory (ADR-033 §5).
