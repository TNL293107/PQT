# ADR-040: Research validation

**Status:** Accepted (Lead, 2026-12-08, after QA + QC review: 6 blockers and 12 minor points, all applied; controls checked by simulation over three seed sets) · **Date:** 2026-12-08 · **Phase:** Sprint 13 (Phase 8)

## Context

Phase 8's exit is a strategy report that states its own probability of being overfit
(`docs/roadmap/sprint-12-13-plan.md`). Sprint 12 gives a backtester (ADR-039). Each run is a U9
trial that stores its per-period returns.

U9 counts every configuration tried, failed ones included (ADR-036 §5, `TrialFailedError`).
The Deflated Sharpe Ratio (DSR) and the Probability of Backtest Overfitting (PBO) need exactly
that count.

The constraint is the sample: about 24 monthly periods (ADR-033 §5). Every method that splits
time cuts it further. A number computed from 3 periods is noise presented as a result.

## Decision

**v1 is one validation job per method.**
- **Reads:** recorded backtest trials and their artifacts, from the research store only. Never
  the market-data DB.
- **Records:** each job is a U9 run in a separate validation experiment, so it does not inflate
  the backtest's trial count.
- **Outputs:** the statistic with its effective sample, or "absent" with a reason when the
  sample is below the method's floor.
- **Reproducible:** `reproduce_run` of a validation run gives an identical statistic.

### Definitions shared by every method

- **Period:** rebalance to rebalance. A trial's per-period returns are its ADR-039 artifact.
- **Sharpe:** the per-period mean over the per-period sample standard deviation (ddof = 1).
  - It is not annualised.
  - A trial with zero variance (for example, cash only) has Sharpe 0.
- **N:** the number of non-reproduction runs of the backtest experiment at validation time,
  failed included. It is read from `research.runs` and never passed in.
  - **N_s** is the number of succeeded runs. Only those have returns.
- **Holdout:**
  - It is the last `holdout` periods of the window, default **8**.
  - It is fixed before the first backtest trial of the experiment, in a new
    `research.experiments.holdout_periods` column (a backend migration).
  - A backtest run is **refused** unless its experiment already exists with `holdout_periods`
    set. `insert_run`'s auto-create therefore never makes a backtest experiment.
  - The Tester also checks the experiment's `created_at_utc` against the earliest run's
    `started_at_utc`.
  - **Only the OOS job reads the holdout periods.** Every other method runs on the in-sample
    window, so the holdout is looked at exactly once.
- **Pre-registered parameters:** `holdout`, `regime_lookback` and the walk-forward windows are
  stored with the experiment before its first trial, for the same reason.

### The methods

1. **Out-of-sample (OOS).**
   - The in-sample winner is the trial with the highest in-sample Sharpe among all succeeded
     trials, perturbations included. Ties go to the lowest `trial_index`.
   - Output: the winner's in-sample and OOS mean and Sharpe.
   - Floor: at least 6 periods on each side. The default split of about 24 periods is 16 + 8.
2. **Walk-forward, selection only.** The catalogue features have no fit.
   - At each fold, pick the trial with the best Sharpe over the past `train` periods (a
     **rolling** window). Record its next `test` periods.
   - The step is `test`. Defaults are `train` = 8 and `test` = 2.
   - On 16 in-sample periods that gives 4 folds: (16 − 8) / 2 = 4.
   - Output: the mean and Sharpe of the concatenated selected returns, and the fold count.
   - Floor: at least 3 folds.
3. **Perturbation.** Each perturbation is a new backtest trial. It counts in N and is in the PBO
   matrix.
   - Parameter: the quantile count, ± 1.
   - Lookback: a lookback step is a new feature version, so it is in scope only where the
     catalogue defines one. None is defined in v1.
   - Universe: drop one name, for each name.
   - Cost: × 0.5 and × 2.
   - Drop one sector is **not** in v1: no point-in-time sector exists (ADR-035 §3).
   - Output: min, median and max of each metric.
   - "The edge collapses" means the median Sharpe across perturbations is at most half the
     winner's.
   - Raw N then counts many near-duplicate trials, which is conservative for DSR. The report
     says so.
4. **Regime split.**
   - The regime is defined ex ante from the dataset itself, because no index series is
     exported:
     - Take the equal-weight mean of the members' daily adjusted returns, and cumulate it into
       an index. This avoids a mean of price levels, which high-priced names and membership
       changes would distort.
     - The regime is that index above or below its trailing `regime_lookback`-session mean
       (default **60**).
   - The dataset request needs `history_sessions` ≥ `regime_lookback`. Otherwise the early
     periods are absent from the split.
   - A period's regime is the state at its starting rebalance session t, read point in time.
   - It is never derived from the strategy's returns.
   - Output: per-regime mean, Sharpe and period count.
   - Floor: at least 6 periods per regime, else that regime is absent.
5. **Deflated Sharpe Ratio** (Bailey & López de Prado, 2014). The selected trial is the
   in-sample winner, scored on the in-sample window.
   - SR0 = √V · ((1 − γ) · Φ⁻¹(1 − 1/N) + γ · Φ⁻¹(1 − 1/(N·e))), where:
     - γ is the Euler–Mascheroni constant (0.5772…);
     - V is the sample variance (ddof = 1) of the N_s trials' Sharpe ratios.
   - DSR = Φ( (SR − SR0) · √(T − 1) / √(1 − γ₃ · SR + ((γ₄ − 1) / 4) · SR²) ), where:
     - SR is the winner's per-period Sharpe;
     - T is the number of in-sample periods;
     - γ₃ is the population skewness and γ₄ the population, **non-excess** kurtosis (3 for a
       normal distribution).
   - N is the raw count, not an "effective number of independent trials". That is conservative.
   - If V = 0, then SR0 = 0 and DSR is the probabilistic Sharpe ratio.
   - The decision threshold is **0.95**.
   - Floor: N ≥ 2 and T ≥ 12, in-sample.
   - Computed with `statistics.NormalDist`; no new dependency.
6. **PBO via CSCV** (Bailey, Borwein, López de Prado & Zhu, 2017, §2).
   - M is the in-sample return matrix, T rows × N_s columns.
   - If T mod S ≠ 0, the earliest T mod S rows are dropped.
   - M is cut into S row blocks; S is even, default **4**. On 16 periods that gives
     C(4, 2) = 6 combinations, and the report states the count.
   - For each combination c:
     - J is S/2 blocks and J̄ is the complement.
     - n* is the argmax of Sharpe on J. Ties go to the lowest `trial_index`.
     - ω̄_c is the rank of n* by Sharpe on J̄, ascending from 1 to N_s with average ranks for
       ties, divided by (N_s + 1).
     - λ_c = ln(ω̄_c / (1 − ω̄_c)).
   - PBO = #{c : λ_c ≤ 0} / C(S, S/2). An ω̄ of exactly 0.5 counts as overfit.
   - Floor: N_s ≥ 2 and T ≥ 2S.
   - Backtest trials only. Phase 7's evaluation runs store no period returns (plan, decided
     2026-11-02).

### Controls first

Before any method runs on real trials, it must pass synthetic controls. They use invented
numbers only (ADR-041).
- N = 20 trials.
- T = 16 in-sample periods, the window the methods run on, plus 8 holdout periods for OOS.
- A single seed passes or fails by luck: with S = 4, PBO takes only seven values. So the noise
  and genuine controls are **statistics over K = 200 fixed seeds**. QA + QC checked the
  thresholds below by simulating the formulas above.

- **Pure noise**, over the K seeds:
  - mean PBO in [0.45, 0.55];
  - the share of seeds with DSR ≥ 0.95 is at most 5%;
  - mean OOS return and mean walk-forward return within 2 standard errors of 0;
  - perturbation: the edge collapses.
- **Memorised library**, single seed: each series is demeaned to zero over the in-sample window (the matrix PBO runs on), so
  the in-sample winner is the out-of-sample loser. PBO ≥ 0.9.
- **Genuine edge:** one trial carries a persistent mean at a per-period signal-to-noise ratio
  of **2.0**, among noise trials. Over the K seeds:
  - the share with DSR ≥ 0.95 is at least 90%;
  - the share with PBO ≤ 0.1 is at least 85%.
  - On every seed, OOS mean > 0.
- **Hand values.**
  - DSR on a small case, computed from the formula above.
  - CSCV on a matrix of T = 8 rows by N = 4 trials with S = 4, all 6 combinations enumerated by
    hand.

## Alternatives

- **Pass N as a parameter.** Easy to understate. Rejected: it is read from U9.
- **Export VN-Index for regimes.** It needs a manifest schema and exporter change, and DB
  coverage is unchecked. The member-mean proxy is point in time today. Revisit if a report
  needs the index itself.
- **PBO over Phase 7's evaluation runs.** They have no period returns. Rejected for v1.
- **scipy.** It is used only for the normal CDF and its inverse, which the standard library
  already has. Rejected.
- **Regimes from the strategy's realised volatility or drawdown.** That is look-ahead disguised
  as a regime. Rejected.

## Consequences

- QA + QC writes the control and hand-value tests before code, as for ADR-039.
- One backend migration: `research.experiments.holdout_periods` plus the pre-registered
  parameters.
- Every Phase 8 number on this window is exploratory (ADR-033 §5). The report states each
  method's effective sample and which methods were absent and why.

## Clarifications (2026-12-14)

The Lead's rulings on points of the interface this ADR left open, settled while building
`personal_quant.validation` (PR #49) and its follow-up. Each has a test in
`quant/tests/test_validation.py` or `test_validation_controls.py`.

- **Walk-forward with a remainder (method 2).** When `T − train` is not a multiple of `test`, the
  earliest `(T − train) mod test` periods are dropped, so the last fold ends on the last period.
  This matches CSCV, which also drops its remainder from the front.
- **Perturbation has no floor (method 3).** This ADR sets none, so its result carries no `absent`
  field. A call with no perturbed trials is an error (`ValueError`), not an absent result: it
  means the perturbations were never run, not that the sample was small.
- **Regime split (method 4).** The result always holds both regimes, `up` and `down`. A regime
  below its floor of 6 periods, including one with no periods at all, has its mean and Sharpe
  absent with the reason.
- **Trial count (method 5).** `deflated_sharpe` refuses (`ValueError`) a `trial_count` below the
  number of succeeded trials it is given. N counts every non-reproduction run, failed included,
  so it can never be smaller than N_s; a smaller one means N was read wrongly.
- **Regime state at t (method 4).** The trailing mean includes session t itself: the state at the
  close of t uses sessions t − `regime_lookback` + 1 through t, all known at that close, so it
  stays point in time.
- **A winner without an edge (method 3).** When the winner's Sharpe is 0 or below, the edge
  "collapses" whatever the perturbations do: there is no edge to keep. The output also gives the
  min, median and max of the perturbations' mean return, beside their Sharpe.
- **Exact ties.** The tie rules (methods 1, 2 and 6) compare Sharpe ratios exactly, as rationals,
  when the floats are within rounding of each other, so two trials with mathematically equal
  Sharpe tie even when their floats differ in the last bit.

### The validation jobs (sprint 13 phase 2)

The Lead's rulings on the gaps found while building the `validation` queue job
(`personal_quant.worker.validation`). Each has a test in `quant/tests/test_validation_job.py`.

- **Pre-registered settings.** The job reads `regime_lookback` (default 60), `walk_forward_train`
  (default 8) and `walk_forward_test` (default 2) from the experiment's pre-registered
  parameters. A value that is not a whole number in range is refused. PBO's S is fixed at 4.
- **Whose returns.** The regime split and the perturbation check are of the in-sample winner: the
  best in-sample Sharpe over every succeeded trial, perturbations included, as in method 1.
- **The index's members.** A session's return is averaged over the instruments that are members
  on that session, the one whose return is measured, and have a close on it and the session
  before. So a joiner's return into its first member session counts, and a leaver's return into
  the session after its last does not.
- **The regime's session.** A trial's period starts at its first fill's open. Its regime is read at
  the close of the session before, the rebalance session t, so nothing inside the period is used.
- **Perturbations, from the run parameters.** A trial is a perturbation of the winner when its
  parameters equal the winner's except that either its `quantiles` differ by exactly 1, or every
  cost is the winner's × 0.5, or every cost is × 2, or its `exclude` holds the winner's exclusions
  and exactly one ticker more (drop one name). The `targets_hash` follows the change. A winner
  with no perturbation trial is refused. A trial recorded before `exclude` existed excluded
  nothing. A trial with the winner's own parameters (a resubmission) is never its perturbation,
  even when every cost is 0, so that Ã— 0.5 and Ã— 2 leave it unchanged.
- **One build, one calendar.** Trials that read more than one dataset build, or whose periods do
  not start on the same sessions, are refused for every method: a validation compares trials
  period by period.
- **N on reproduction.** N is read from U9 when a validation runs, and recorded with it, with the
  source runs and their artifacts' SHA-256. A reproduction replays the recorded N and sources,
  since an identical statistic needs identical inputs. "Never passed in" applies to submitting a
  job. A reproduction is refused if a source artifact changed, the holdout changed, or the
  experiment now has fewer trials than recorded.
- **Absent.** A method below its floor records its statistic as null; the reason is in the job's
  result.
