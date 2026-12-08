# ADR-039: Backtester semantics under Vietnamese market rules

**Status:** Accepted (Lead, 2026-12-08, after QA + QC review: 3 blockers and 7 minor points, all applied) · **Date:** 2026-12-08 · **Phase:** Sprint 12 (Phase 8)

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
2. **T+2.** Shares bought at T arrive around noon on T+2 and are sellable from that afternoon.
   Sale cash arrives on T+2 at an unverified time. A fill at an open therefore uses both only
   from **the open of f+3**:
   - A share bought at fill session f is sellable from the open of f+3.
   - Sale proceeds from session f are usable from the open of f+3.
   - A buy that needs unsettled proceeds is deferred to the open of f+3. The same target
     quantities are re-checked against that bar's rules.
   - A buy that settled cash covers fills at f.
   - Grounds (QA + QC research, 2026-12-08):
     - Circular 120/2020/TT-BTC Art. 7: a buy needs enough money in the account.
     - Same-day reuse of sale proceeds is a broker advance (a loan), not a market right.
     - Circular 68/2024/TT-BTC drops pre-funding for foreign institutions only.
     - Selling shares that have not arrived is not live.
   - Margin and advances are out of scope.
3. **Lots.**
   - v1 trades HOSE names only (VN30). Another venue is refused, not approximated.
   - Each session's venue comes from venue history (ADR-028). A held name that moves off
     HOSE is sold at the next open as in rule 8, and is not bought there.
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
     with ticks from `TickSchedule` (Domain/Exchanges).
   - The reference is the previous raw close. On an ex-date it is that close restated for the
     entitlement and rounded to the nearest tick, the rule `TickSchedule` documents.
   - If PQT's adjustment and the exchange's reference differ, the lock test can be off by one
     tick. The trade log flags every fill within two ticks of a band edge, so it can be checked.
   - QA + QC found this in review (B2/B3, 2026-12-08). Adjusted prices would test the wrong
     number before every ex-date and pick the wrong tick band.
   - A day that opens inside the band fills, even if it later closes at the limit. Daily bars
     cannot say more, and the trade log flags such days.
5. **Costs.** One cost model in the system: ADR-037's `CostModel`, split per leg.
   - A buy pays `buy_fee + spread/2 + slippage` on its notional.
   - A sell pays `sell_fee + sell_tax + spread/2 + slippage`.
   - The two legs sum to `round_trip`.
   - A run with any cost figure `None` is refused, not defaulted.
6. **Participation cap.**
   - An order fills at most `participation` × the **signal session t's** volume, in the
     dataset's adjusted shares. t's volume is known when the order is placed. The fill bar's
     full-day volume is not known at the open.
   - The unfilled remainder is **dropped**, not carried; the next rebalance re-targets.
   - Turnover is not used: CafeF reports none.
7. **Corporate actions.**
   - Holdings are valued on the adjusted series only. Its factors already carry splits,
     bonuses and cash dividends (ADR-014), so **no dividend is credited**. That avoids a double
     count.
   - The ledger, cash and marks are in adjusted terms. An order is sized and lotted in **raw**
     shares at its fill bar, the shares the exchange trades. Raw shares = adjusted shares ×
     `price_factor`, and raw price = adjusted price / `price_factor`, so cash moves raw quantity
     × raw price, which equals adjusted quantity × adjusted price. The rule 6 cap is counted in
     adjusted shares and converted to raw at the fill bar before lots (Moderator, option (a),
     2026-12-08).
8. **Universe exits.**
   - A point-in-time dataset holds no bar after a name's last member session
     (`LocalDatasetProvider` refuses one). So the exit is traded inside the spell.
   - A held name that leaves the universe is sold at the **open of its last member session**,
     under rules 4–6. This holds when its removal was announced before that session
     (`removal_announced_on` strictly earlier than that session, ADR-025), so the sale uses
     nothing it could not know. A notice dated on the last member session itself falls back to the last member close.
   - The position is closed at its **last member close**, net of sell costs, and flagged in the
     trade log, when:
     - the removal was not announced in time;
     - rule 4 blocks the open sale;
     - rule 6 leaves a remainder.
     This is the one exception to rule 1's open fills: no later bar exists.
   - QA + QC found this while writing the fixtures (2026-12-08). It replaces "the open after the
     last member session" and its retry, which a point-in-time dataset cannot supply.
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
    - The trade log records each order's target and filled quantity, and why they differ
      (lot, cap, lock, T+2 deferral or cash).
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
  QA + QC writes them, with invented numbers only, after this ADR is Accepted (ADR-041). The
  plan's real FPT 2016 case is not a fixture. Four tests are added to the plan's table:
  - the T+2 deferral to f+3;
  - the exit when the last open is locked or the removal was not announced in time (rule 8);
  - the dependence on `initial_capital` (rule 9);
  - the partial-lock and near-band flags (rule 4).
- Value strategies over the current window read no vendor line (ADR-038, fetch dating). The
  first real backtest uses the price features, and the report says why.
- Every Phase 8 result on this window is exploratory (ADR-033 §5).

## Clarifications (2026-12-08)

The Lead's rulings on gaps QA + QC found while reviewing the acceptance tests against this ADR,
and the Moderator's choice of units. Each has a test in `quant/tests/test_backtester_acceptance.py`.

- **Units (rule 7, Moderator option (a)).** A target quantity is `floor(weight × capital / raw
  open of the fill bar)` in raw shares, then lots, the cap and cash. The ledger, cash and marks
  are adjusted (rule 7). The trade log records exchange terms: the quantities are raw shares and
  `price` is the raw price. `adjusted_quantity` and `adjusted_price` are kept for audit.
  - REVISION 3: an order is **held in adjusted shares**, the ledger's unit.
  - At each fill bar it is converted to raw with that bar's `price_factor`, then capped, then
    lotted.
  - A full exit sells `held_adjusted × price_factor` of the fill bar.
  - So an order deferred across an ex-date fills the restated quantity. Without this, a raw
    quantity carried across a 2-for-1 split would buy half of what it should, or leave half the
    holding unsold (Tester, HIGH-1).
- **Trade quantities and fractional exits (rule 7, Lead, REVISION 3).** The quantities and
  prices in the trade log are always plain-notation `Decimal`s (never `2.000E+4`).
  - A quantity is normally a whole number of shares.
  - After a cash-dividend ex-date, a full exit may come to a fractional number of raw shares.
    The adjusted series reinvests the dividend in the holding, so `held_adjusted × price_factor`
    need not be whole.
  - The engine sells exactly that fraction, so the position closes, and flags the trade
    `"fractional"`.
- **Sizing equity (rules 1 and 9).** The "capital" an order is sized on is the equity valued at
  the fill bar's open, the price the market-on-open order fills at. It is not the equity at the
  close of t. Using the same open for the quantity and the valuation keeps them consistent. A
  rebalance to unchanged weights therefore trades nothing.
  - `simplification:` a real ATO order on HOSE states its quantity before the open is known. The
    backtest instead sizes it with the open.
  - This adds no new look-ahead: the original contract already divides the weight by the open
    (`floor(weight × capital / open)`), so valuing the equity at that same open uses no
    information the sizing did not already use. Lead decision, 2026-12-08.
- **Ex-date reference (rule 4).** The reference for session t is the adjusted close of t−1 divided
  by the `price_factor` of t, rounded to the nearest tick. This is "the previous raw close restated
  for the entitlement".
- **Venue (rule 3).** v1 refuses a dataset in which any name's venue is not HOSE. A name that leaves
  HOSE mid-window cannot be detected from the manifest. That is a Known limit (below).
- **A deferred buy against a newer rebalance (rules 2 and 6).** A buy deferred under rule 2 is
  cancelled when a newer rebalance's orders are placed before it fills. The newer targets
  supersede it, as an unfilled remainder is dropped under rule 6.
- **The cap on a deferred fill (rules 2 and 6).** An order deferred to the open of f+3, a buy
  or a sell, is capped by the volume of session f+2, the last session known at that open
  (REVISION 3 extends this to sells).
- **Experiment name (rule 10, REVISION 3).** The name is `backtest/{dataset_id}/{constructor}`,
  with the constructor in lower snake_case (`TopQuantile` → `top_quantile`).
  - It must match the Domain's experiment regex `^[a-z0-9][a-z0-9_\-./]*\z` (`Experiment.cs`,
    the worker's `_EXPERIMENT`).
  - Fixed weight targets are named `fixed_targets`.
  - A weight function given without a `constructor` is refused (`ValueError`), because the
    experiment would otherwise be filed under a guess.
  - Costs, the cap and the capital go in `params`, so a changed cost is a new trial of the same
    experiment.

## Known limits

- **Cash dividends are reinvested through the adjusted ledger.**
  - The adjusted series carries each cash dividend (rule 7), so a held position grows in raw
    terms by the dividend instead of crediting cash. A real account receives the dividend as
    cash and holds a whole number of shares.
  - A position held across a cash-dividend ex-date can therefore come to a fractional number
    of raw shares.
  - A full exit sells that fraction and flags it `"fractional"` (Clarifications). A partial
    sale is lotted in whole shares as usual.
  - The equity is right on the adjusted series, but the share count and the cash timing differ
    from a real account. A raw-share ledger with entitlements would remove this; it is out of
    scope for v1.
- **A name leaving HOSE mid-window** cannot be detected from the manifest, so v1 cannot sell it
  as rule 3 asks. A dataset is refused only when a name's manifest venue is not HOSE.
- **Raw prices are derived, not stored.** The engine derives a raw price as adjusted /
  `price_factor`. If the export rounded an adjusted price, the derived raw price can sit a
  fraction off the tick grid. The lock test can then be off by one tick, and the trade log's
  near-band flag is the check (rule 4). Storing raw OHLC in the dataset would remove this.
