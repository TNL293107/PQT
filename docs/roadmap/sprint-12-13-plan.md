# Sprints 12–13 — Phase 8 plan

Drafted by QA + QC on 2026-11-02; adopted when the operator opened Phase 8 on 2026-12-08. It moves Phase 8 from the old
`sprint-plan.md` slot (sprints 10–11) to sprints 12–13, after Phase 7 closes in
sprint 11. Scope is the roadmap's row 8: "Event-driven backtest under
Vietnamese market rules, plus research validation: walk-forward, out-of-sample,
perturbation, Deflated Sharpe Ratio, PBO" (`pqt-roadmap-v2.md` line 151).

What already exists to build on:

- `Backtester` and `ResearchValidator` protocols (`research/protocols.py`
  lines 289 and 305): `run(dataset, strategy) → PeriodReturn[]` and
  `validate(returns, trial_count) → metrics`. The signatures are a starting
  point, not a contract; ADR-039 may change them.
- Venue price limits in the domain (`Exchanges/PriceLimit.cs`, the fraction per
  venue) and the band check in `BarQualityInspector`, which already rounds the
  reference price to a tick.
- U9: `research.runs` with `trial_index` / `trial_count`, `reproduce_run`, and
  the queue for research jobs (11.5).
- Phase 7: a labelled dataset (ADR-034), 8 catalogue features, transforms
  (ADR-035), the evaluation job (ADR-036), calibration and EV (ADR-037).

## The constraint that shapes both sprints

The window is ~24 monthly rebalances of ≤ 30 names (ADR-033 §5). A backtest on
it is a test of the **machinery**, not evidence for a strategy. Validation
methods that split time (walk-forward, out-of-sample, CSCV) cut 24 periods into
even fewer; every method must report its effective sample, and the Phase 8
report must say that no strategy claim is supported on this window.

---

## Sprint 12 — the event-driven backtester under Vietnamese rules

### ADRs before any code

**ADR-039 Backtester semantics** (Lead). It must decide:

1. **Event order per session. Decided (Lead, 2026-11-02): fill at the NEXT
   OPEN.** The signal is computed at the close of t; filling at t's close
   would trade on a price the signal already saw. Bars carry `open`
   (`protocols.py:70`). Intraday paths are unknown on daily bars (a bar that
   touches the ceiling may have traded below it earlier); the ADR says so.
2. **T+2 settlement. Decided (Lead, 2026-11-02): T+2.** The binding plan is
   `sprint-plan.md:149`; "T+2.5" appears only where the roadmap lists what
   other tools get wrong (line 979, OpenBB). Superseded by ADR-039 §2 (2026-12-08): shares
   arrive around noon on T+2 and sale cash on T+2 at an unverified time, so a
   fill at an open uses both from the open of f+3.
3. **Lots.** 100 shares on HOSE and HNX; UPCOM differs (and odd lots exist).
   Quantity is floored to a lot; the remainder stays cash. State the rounding.
4. **Price bands.** Fill only inside the venue's band of t+1, from
   `PriceLimit` with the tick rounding the inspector uses. **No fill at a locked
   limit**: define "locked" on daily bars (high = low = ceiling for a buy, or
   = floor for a sell). A partial-lock day (close at the limit, range wider) —
   fill or not? State it.
5. **Costs.** Buy and sell broker fee, 0.1% sell tax, spread and slippage:
   reuse ADR-037's `CostModel` (one cost model in the system, not two).
6. **Participation cap.** At most x% of the bar's volume (or turnover — but
   CafeF carries **no turnover**, sprint 9 backlog; so volume × price, and say
   volume is share-adjusted in the dataset). An unfilled remainder: carried to
   the next session or dropped? State it.
7. **Corporate actions.** Holdings across an ex-date: the dataset is adjusted,
   so a position held through a bonus issue is valued on the adjusted series;
   cash dividends are either in the adjusted series or credited — not both.
   This is the single easiest place to double-count.
8. **Universe exits.** A name that leaves VN30 while held: forced sale at the
   next fill, or held until the next rebalance? Phase 7 valued it at its last
   member close; the backtester must choose a tradable rule.
9. **Output and recording.** A run is a U9 trial (strategy `backtest`, its own
   experiment, every parameter in `params`), with the daily equity curve and
   the per-trade log as artifacts (`research.run_artifacts` exists).

### Done means

- A `Backtester` that replays a strategy over a **canonical dataset only**
  (no live DB reads), as a queued worker job, recorded as a counted trial and
  reproducible with `reproduce_run`.
- Every rule in ADR-039 has a hand-computed test, and a mutant that breaks the
  rule is killed.

### Acceptance tests (QA + QC writes them before code, from ADR-039)

Each on a tiny synthetic dataset where the answer is computed by hand:

| Rule | Test | Mutant it must kill |
| --- | --- | --- |
| Lot | order for 250 shares fills 200; remainder stays cash | no rounding / round half up |
| T+2 cash | sale proceeds from fill f unusable for a buy before the open of f+3, usable then | cash available same day, or at f+2 |
| T+2 shares | shares bought at fill f cannot be sold before the open of f+3 | sell at f+1 or f+2 |
| T+2 deferral | a buy needing unsettled proceeds is deferred to the open of f+3 and re-checked against that bar | buy filled at f with unsettled cash |
| Band | a buy priced above t+1's ceiling does not fill | band ignored |
| Locked limit | high = low = ceiling: no buy fill; same at floor: no sell fill | fill at the locked price |
| Cost | one round trip by hand: fees + 0.1% sell tax + spread + slippage | sell tax missing / charged on buys |
| Participation | an order larger than x% of volume fills only x%; remainder per ADR | no cap |
| Corporate action | hold through an invented bonus issue (invented numbers only, ADR-041): equity unchanged across the ex-date except for the market move | double-counted dividend |
| Universe exit | an announced leaver is sold at the open of its last member session; if that open is at the floor, the cap leaves a remainder, or the removal was not announced strictly earlier, it closes at the last member close, flagged | sold at the locked price, sold before the announcement, or held past the exit |
| Initial capital | the same strategy at two capitals gives different fills where lots bind | lots ignored |
| Near-band flags | an open inside the band that closes at the limit fills and is flagged; a fill within two ticks of a band edge is flagged | flag missing |
| Look-ahead | a strategy reading t+1's bar to decide at t is refused by the harness | — |
| Recording | a changed cost or cap is a new trial; reproduce gives identical equity | — |

Plus a **frictionless reconciliation**: with costs 0, no bands, no lots, no cap,
the backtester's period returns equal an **open-to-open twin** of Phase 7's
`forward_returns` on the same rebalances, to 1e-12. Not `forward_returns` as
is: that label is close-to-close, and the backtester fills at the next open
(ADR-039 §1). The twin is a test helper, and the ADR states the difference.

### Reads from Phase 7

A strategy turns a feature's cross-section (through the harness, transformed per
ADR-035) into target weights (`PortfolioConstructor`, e.g. `TopQuantile`). The
backtester reads bars from the same labelled dataset build, never a different
one, so a backtest and its factor report name the same content hash.

---

## Sprint 13 — research validation

### ADRs before any code

**ADR-040 Research validation** (Lead). It must decide, per method, its
definition, its parameters, and **what it outputs when the sample is too
small** (absent with a reason, never a number from 3 periods):

1. **Walk-forward:** window lengths in rebalances, step, refit or not (the
   catalogue features have no fit, so "walk-forward" is selection-only: which
   configuration was best in-sample, and how it did next).
2. **Out-of-sample:** a holdout carved from the end of the window, decided
   **before** any run and recorded, so it cannot move after a look.
3. **Perturbations:** parameter (quantiles ± 1; a lookback step only where the catalogue defines a feature version, none in v1), universe (drop-one
   name; drop-one sector is out of v1, no point-in-time sector, ADR-040), cost (×0.5, ×2); output is the distribution, not a
   best case.
4. **Regime split:** define regimes ex ante (a cumulated equal-weight member-return index above/below a
   trailing average, known at t) — never by looking at the strategy's returns.
5. **Deflated Sharpe Ratio** (Bailey & López de Prado): inputs are the
   strategy's Sharpe, its skew and kurtosis, the number of periods, and
   `trial_count` from U9 plus the variance of Sharpe across those trials. State
   which trials count (the experiment's, all of them, failed included).
6. **PBO via CSCV:** the number of partitions S (even; with ~24 periods, S is
   at most 6–8, so the combinations are few — state it), the performance
   measure, and that PBO uses the **whole matrix of trials**, which requires
   every trial's period returns to be stored, not just summary metrics. That
   is a storage decision: per-period returns as a run artifact.

### Done means

- A `ResearchValidator` job per method, recorded in U9, reproducible.
- A Phase 8 report on the Phase 7 strategies that states its own probability
  of being overfit (the old plan's exit, kept).
- Each method **first flags a synthetic known-overfit control** before it is
  run on real results.

### Acceptance tests (QA + QC, before code)

**The overfit control.** A synthetic "strategy library": N strategies whose
returns are pure noise (seeded), from which the best in-sample is picked. On it:

| Method | Must show |
| --- | --- |
| Out-of-sample | over 200 seeds, the in-sample winner's mean OOS return is within 2 standard errors of 0 (not its IS mean) |
| Walk-forward | over 200 seeds, the mean selected-configuration return is within 2 standard errors of 0 |
| Deflated Sharpe | on pure noise over 200 seeds, DSR ≥ 0.95 on at most 5% although the raw Sharpe is high |
| PBO via CSCV | pure noise over 200 seeds: mean PBO in [0.45, 0.55]; a memorised library (series demeaned over the in-sample window): PBO ≥ 0.9 (ADR-040) |
| Perturbation | the winner's edge collapses under small changes |

**The genuine control.** A synthetic strategy with a planted, persistent edge
(returns = signal + noise, per-period signal-to-noise 2.0, N = 20, T = 16
in-sample): over 200 seeds, DSR ≥ 0.95 on at least 90% and PBO ≤ 0.1 on at least 85%,
and OOS mean > 0 on every seed (ADR-040). A method that flags this one is broken in the other direction.

**Hand values.** DSR on a small case computed from the published formula by
hand; CSCV on a tiny matrix (e.g. 4 strategies × 8 periods, S = 4) with every
combination enumerated by hand.

**Trial count is read, not passed.** DSR reads `trial_count` from the
experiment in `research.runs`; a test inserts N trials and asserts DSR uses N,
and that a reproduction does not raise it.

### Reads from Phase 7 and sprint 12

The trials Phase 7 recorded (14 in sprint 10, then sprint 11's re-run under a
new experiment) and sprint 12's backtest trials. PBO needs **per-period
returns** for every trial: Phase 7's evaluation runs store summary metrics only,
so **PBO is over backtest trials only** in sprint 13 (decided, Lead,
2026-11-02), with every backtest trial's per-period returns stored as a run
artifact from sprint 12 on. Re-running Phase 7 with artifacts is not needed for
Phase 8's exit.

---

## Dependencies and risks

- **ADR-038 (fiscal-2026 fundamentals).** Any value-based strategy (`value_ep`,
  `value_bp`, `quality_roe`, `size`) reads statements that are up to nine
  months stale for every non-bank through 2026 until ADR-038's vendor source
  lands. A backtest of those strategies over 2026 would trade on stale
  fundamentals **as if they were current** — that is not look-ahead, but it is
  a silent degradation the report must state. **The Moderator decides**
  (raised by Lead, 2026-11-02). Until then, sprint 12's first real backtest
  uses the **price features only** (`momentum_12_1`, `momentum_6_1`,
  `volatility_60`), and the report says why.
- **GAS**: `value_ep` and `quality_roe` absent at every session (sprint 9
  backlog); a value strategy simply never holds GAS on those features.
- **No turnover from CafeF**: the participation cap uses volume × price, and
  `liquidity_20` stays out.
- **Sample size**: see the top. The Phase 8 report on real data will be
  exploratory; its value is that the machinery is proven on the controls.
- **Order of work**: ADR-039 → fixtures → backtester (sprint 12); ADR-040 →
  controls → validators (sprint 13). The overfit and genuine controls can be
  written in sprint 12 while the backtester is built, since they need only
  synthetic return matrices.

## Decisions (Lead, 2026-11-02) and what is still open

1. **T+2**: shares and sale cash usable from the open of f+3 (ADR-039 §2, revised 2026-12-08).
2. **Next open** for fills (ADR-039 §1); the reconciliation uses an
   open-to-open twin.
3. **PBO over backtest trials only**; per-period returns as a run artifact from
   sprint 12.
4. **Open, the Moderator's call:** whether value strategies wait for ADR-038's
   import. The import ran on 2026-11-22, but its vendor lines are dated at
   fetch, so they do not reach a backtest window that ends before then.
   Meanwhile, price features only.

Next: Lead writes ADR-039; QA + QC writes the sprint 12 fixtures once it is
accepted.
