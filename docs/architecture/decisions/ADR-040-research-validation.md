# ADR-040: Research validation

**Status:** Proposed (Lead, 2026-12-08; awaiting QA + QC review) · **Date:** 2026-12-08 · **Phase:** Sprint 13 (Phase 8)

## Context

Phase 8's exit is a strategy report that states its own probability of being overfit
(`docs/roadmap/sprint-12-13-plan.md`). Sprint 12 gives a backtester (ADR-039). Each run is a U9
trial that stores its per-period returns.

U9 counts every configuration tried (`trial_index`, `trial_count`, `research/experiments.py`).
The Deflated Sharpe Ratio (DSR) and the Probability of Backtest Overfitting (PBO) need exactly
that count.

The constraint is the sample: about 24 monthly periods (ADR-033 §5). Every method that splits
time cuts it further. A number computed from 3 periods is noise presented as a result.

## Decision

**v1 is one validation job per method. Each reads recorded backtest trials only, never the
live DB. Each is recorded as a U9 run in a validation experiment, so it does not inflate the
backtest's trial count. Each outputs either its statistic with its effective sample, or
"absent" with a reason when the sample is below the method's floor.** The methods:

1. **Out-of-sample (OOS).**
   - The holdout is the last `holdout` periods of the window. It is fixed **before** any backtest
     run of the experiment, and recorded on the experiment. It cannot move after a look.
   - The job reports the in-sample and OOS means and Sharpe ratios of the in-sample winner.
   - Floor: at least 6 periods on each side.
2. **Walk-forward, selection only.** The catalogue features have no fit, so "walk-forward"
   means: at each fold, pick the configuration best over the past `train` periods, then record
   its next `test` periods.
   - Fold step is `test`.
   - Output: the concatenated selected returns and the number of folds.
   - Floor: at least 3 folds.
3. **Perturbation.** Each perturbation is a new backtest trial, so it counts in `trial_count`.
   - Parameter: ± one step of the lookback, and the quantile count.
   - Universe: drop one name, for each name.
   - Cost: × 0.5 and × 2.
   - Output: the distribution (min, median, max) of each metric, never a best case.
4. **Regime split.**
   - Regimes are defined ex ante from data known at t: VN-Index close above or below its trailing
     `regime_lookback`-session mean. They are never defined from the strategy's returns.
   - Output: per-regime mean, Sharpe and period count.
   - Floor: at least 6 periods per regime, else that regime is absent.
5. **Deflated Sharpe Ratio** (Bailey & López de Prado, 2014).
   - Inputs:
     - the selected trial's per-period Sharpe;
     - the skewness and kurtosis of its returns;
     - the number of periods T;
     - N = the experiment's `trial_count`, **read from `research.runs`, never passed in**, with
       failed trials included and reproductions excluded;
     - the variance of the per-period Sharpe across the experiment's trials.
   - The benchmark Sharpe is the expected maximum of N draws with that variance. DSR is the
     probability that the true Sharpe exceeds it.
   - Floor: N ≥ 2 and T ≥ 12.
   - Computed with `statistics.NormalDist` from the standard library; no new dependency.
6. **PBO via CSCV** (Bailey, Borwein, López de Prado & Zhu, 2017).
   - The input is the matrix of per-period returns of **every** backtest trial of the
     experiment, T × N.
   - The metric is Sharpe. S is even, with default 6. With about 24 periods, that gives C(6,3) = 20
     combinations, and the report states the count.
   - PBO is the fraction of combinations whose in-sample winner ranks below the out-of-sample
     median.
   - Floor: N ≥ 2 and T ≥ 2S.
   - Backtest trials only. Phase 7's evaluation runs store summary metrics, not period returns,
     so they are not in the matrix (plan, decided 2026-11-02).

**Controls first.** Before any method runs on real trials, it must pass two synthetic
controls, seeded and with invented numbers only (ADR-041):
- **Overfit library:** N pure-noise strategies, and the in-sample best is picked.
  - OOS mean ≈ 0.
  - Walk-forward selected mean ≈ 0.
  - DSR low.
  - PBO ≥ 0.5.
  - The edge collapses under perturbation.
- **Genuine edge:** signal plus noise at a known signal-to-noise ratio. DSR is high, PBO low and
  OOS ≈ IS. A method that flags this one is broken in the other direction.
- **Hand values:** DSR on a small case from the published formula; CSCV on a 4 × 8 matrix with
  S = 4, every combination enumerated by hand.

## Alternatives

- **Pass `trial_count` as a parameter.** Easy to understate. Rejected: it is read from U9.
- **PBO over Phase 7's evaluation runs.** They have no period returns. Re-running them with
  artifacts is not needed for the exit. Rejected for v1.
- **A statistics library (scipy).** It is used only for the normal CDF and its inverse, which
  the standard library already has. Rejected.
- **Regimes from realised volatility or drawdown of the strategy.** That is look-ahead
  disguised as a regime. Rejected.

## Consequences

- QA + QC writes the control and hand-value tests before code, as for ADR-039.
- Every Phase 8 number on this window is exploratory (ADR-033 §5). The report states each
  method's effective sample and which methods were absent and why.
- The holdout must be recorded before the first backtest trial of the real experiment. That is
  a sprint 13 run-order rule, and the Tester checks it.
