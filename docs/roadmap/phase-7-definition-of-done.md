# Phase 7 — definition of done (Sprint 10, item 10.3)

Status: criteria written by Lead on 2026-10-27, before the sprint 10 code, so
the tests target them. Evidence filled by Lead on 2026-10-28 at the end of
sprint 10: all nine criteria. Evidence is filled in at the end of sprint 10 (and in
sprint 11 for the stretch items moved there on 2026-10-27). A criterion with no
evidence is not met. The operator declares Phase 7 complete; this document does
not.

## Criteria

| # | Criterion | Evidence required | Evidence |
| --- | --- | --- | --- |
| 1 | The labelled dataset is real (ADR-034) | A VN30 export from a request (`pqt dataset export --request`), verified in .NET and Python; `LabelledDataset.open` prints the window: first and last scored session, rebalances, names per rebalance (min, median, max) | Dataset `0e7d28336af399e1` v1 (schema 5, request present), exported from `tmp/requests/vn30-sprint-9-1.json` at `dc3652e`, after the GAS re-import: the GAS post-check `tmp/gas-p1-run/shift_after.txt` was written at 21:54 and the export `tmp/gas-p1-run/export-9-1.txt` at 22:06, 2026-10-27 (+07:00). `pqt dataset verify` (.NET) and the Python reader both pass; content hash `f5c7793a…69ec4`. Window: 2024-08-05 → 2026-07-20, 24 rebalances, 30/30/30 names, re-derived by hand 24/24 (Tester + Audit, `tmp/audit-0e7d28336af399e1/verdict.txt`). `to` is 2026-09-17, the end of sourced VN30 membership, not the last bar (2026-10-12) |
| 2 | The catalogue is complete (ADR-033) | All 8 entries in the registry with name, version, inputs, lookback, absence and direction; each with the four §4 tests, gated with every mutant killed | Sprint 9: gates `ba24601` … `5278c5e` (`evidence/sprint-9.md`) |
| 3 | Transforms are versioned and per rebalance (ADR-035) | `raw` and `wz-1`; the hand-computed 5-name case; a change at another session does not change this session's output | `raw` and `wz-1` in `personal_quant.factors.transforms` (PR #4, `d699d83`). Tests: the hand-computed 5-name case (`test_wz1_on_five_names_matches_the_hand_computation`, and QA + QC's acceptance twin), `test_another_sessions_values_do_not_change_this_ones` and `test_a_cross_section_seen_in_between_does_not_change_the_next_result`. Gate: 10/10 mutants killed, the pooled-panel mutant included (`tmp/audit-d699d83/verdict.txt`) |
| 4 | Every factor is evaluated through the job (ADR-036) | One `factor_evaluation` run per feature × transform on the dataset of criterion 1, for the 7 features with data (`liquidity_20` is out, see Known limits): rank IC and IC series, decay, spread, turnover, coverage, each with its period count; one `factor_correlation` run. The evidence states whether the runs were made before or after the GAS re-import | 14 `factor_evaluation` runs (7 features × `raw`/`wz-1`) and 1 `factor_correlation` run on the dataset of criterion 1, at `2faf336`, made **after** the GAS re-import (2026-10-27 14:53 UTC), on the dataset of criterion 1, which was built after it. Every metric carries its period count (`evidence/phase-7-vn30-report.md`). Made by a direct call to the handlers, not through the job queue, so `job_id` is NULL (`tmp/phase-7-eval/report.json`, `note`). The Moderator approved the write in Dev's pane |
| 5 | The count is honest | Every run in `research.runs` with its `trial_index`; the experiment's latest `trial_count` (its highest `trial_index`) equals the number of configurations run, failed and empty ones included, and re-running a configuration without `reproduces_run_id` counts as a new trial; one evaluation run reproduced with `compare_metrics` identical | `phase-7-vn30`: 15 runs = 14 trials (`trial_index` 1..14, 14 distinct `params_hash`, 0 failed) + 1 reproduction (`4c7e5080` of trial 1 `ae6813d6`: no index, 29/29 metrics equal). `trial_count` 14. The correlation run is in `phase-7-vn30-correlation`, so the evaluation count is untouched (Tester + Audit, `tmp/audit-phase-7-runs/verdict.txt`). Code: a failed trial counts and a refused payload does not (PR #1 gate, 17/17 mutants, `tmp/audit-abe0be2/verdict.txt`) |
| 6 | No leak | The look-ahead canary (a feature reading the t + h close) is refused through the job; decay past `to` is dropped; labels are read only outside the harness | `test_a_feature_reading_the_label_close_is_refused_through_the_job` (the canary is refused by the harness through the job); `test_decay_drops_a_rebalance_whose_horizon_passes_the_last_session`; labels via `forward_returns` outside the harness (ADR-036 §6). Gate mutants caught: decay on the raw feature, decay at t + h − 1, decay kept past `to` (`tmp/audit-abe0be2/verdict.txt`) |
| 7 | The report says what it can | A first VN30 factor report generated from recorded runs: the window statement, the ADR-033 §5 sentence ("exploratory"), the `trial_count` beside every number, no ranking of factors by significance; the known limits below stated | `evidence/phase-7-vn30-report.md` (PR #8, `5b054de`): every table generated from recorded runs; the window statement and the ADR-033 §5 sentence; `trial_count` 14; no ranking; "no t here is a significance test"; all 5 cells whose absolute t exceeds 2 named; the Known limits. Gate: every cell re-derived from `report-runs.txt` (`tmp/audit-5b054de/verdict.txt`) |
| 8 | Suites green | .NET unit and integration (Docker), Python, frontend: counts, commit and run date; Tester + Audit gates PASS. `Console.test.tsx` is a known flake under load (UI/UX backlog): a failure there is re-run alone before it counts | At `develop` `6dffdaf`, 2026-10-28, run in sequence by Tester + Audit (`tmp/audit-6dffdaf/verdict.txt`): .NET unit 1,291/1,291 and integration 206/206 (Docker, Testcontainers); Python ruff, format and mypy clean, pytest 400 passed, 14 skipped (13 Qlib, optional per ADR-017; 1 needs a real dataset), job-queue 13 passed against a test database; frontend 306/306 in 28 files (`Console.test.tsx` passed, no flake), lint, typecheck and build clean, `npm audit --audit-level=high` 0. C++ ran in CI only, because this machine has no CMake: CI run `40653587477` at `6dffdaf`, ubuntu and windows, 6/6 tests each; every other CI job passed too |
| 9 | Stretch accounted for | `RUNS` view, calibration/EV, Alpha158 and the Qlib run mapper: done in sprint 11, or moved with a reason (decided 2026-10-27, `sprints-8-10-plan.md`) | Moved to sprint 11 on 2026-10-27 by the Moderator (`sprints-8-10-plan.md`): the `RUNS` view, calibration/EV, Alpha158 and the Qlib run mapper. Not done in sprint 10; Phase 7 closes in sprint 11. **Alpha158 and the Qlib run mapper moved out of Phase 7** (Moderator, 2026-11-02): Qlib is optional (ADR-017) and runs only in the non-required CI job, not on this machine; the native catalogue carries the Phase 7 claims. They go to the backlog with no phase owning them yet |

## Re-evidence, sprint 11.6 close (Lead, 2026-11-29)

Sprint 11.6 re-evidences criteria 1, 4, 5, 7, 8 and 9 on a schema 7 dataset and a new
experiment, `phase-7-vn30-s11`. Criteria 2, 3 and 6 are code properties, so the suites re-check
them (criterion 8) rather than new live runs. The sprint 10 evidence above is kept as the record
and is superseded where this table says so. Every live step had the Moderator's go, recorded in
`tmp/11.6/import/approval.txt` (git-ignored).

| # | Evidence, sprint 11.6 |
| --- | --- |
| 1 | Dataset `0e7d28336af399e1` v1, **schema 7**, content hash `2fa73691…`. It was exported on 2026-11-29 04:38 UTC from the committed request `evidence/phase-7-vn30-request.json`. Schema 7 is a superset of schema 5 with the request present. The export came after the GAS re-import (2026-10-27 14:53 UTC) and after the Vietcap statements import (2026-11-22, from 05:45 UTC). `pqt dataset verify` (.NET) and the Python reader both pass. Window: 2024-08-05 → 2026-07-20, 24 rebalances, 30/30/30 names. `vendor_shares` printed 0 for `size`, `value_ep`, `value_bp` and `quality_roe`. That is the required result: a vendor line is dated at fetch (ADR-038), and every session of the window precedes the fetch. `to` is 2026-09-17, the end of sourced VN30 membership. The id and version repeat sprint 10's build (schema 5, `f5c7793a…`), which was no longer in the dataset volume; the runs record each build's hash, and a reproduce checks it (Known limits of the report) |
| 4 | 14 `factor_evaluation` runs (7 features × `raw`/`wz-1`) and 1 `factor_correlation` run on that dataset, **through the job queue**: `job_id` is not NULL on any run (G4, `tmp/11.6/g4.txt`). This is the claim sprint 10 could not make. Every metric carries its period count. The first submission failed in the queue on a stale worker image ("No handler"). No run row was written, so it is not a trial (ADR-036 §5). The jobs were resubmitted after a rebuild from `develop` `6c94676` |
| 5 | `phase-7-vn30-s11`: 14 trials (`trial_index` 1..14, 14 distinct `params_hash`, 0 failed), `trial_count` 14. Reproduction `f9e50f62` of trial 1 `6f7a70ea`: no index, 29/29 metrics equal. The correlation run is in `phase-7-vn30-s11-correlation`. Tester + Audit re-derived 288 cells from the run metrics and recomputed 126 from the dataset, with 0 mismatches (`tmp/audit-11.6/verdict.txt`) |
| 7 | `evidence/phase-7-vn30-report.md` refreshed from the sprint 11.6 runs (PR #36). It carries the tables generated from the runs, byte-identical on re-render; the window statement; the ADR-033 §5 sentence; `trial_count` 14; no ranking; the 5 cells with \|t\| > 2 named; the vendor share per value feature; the coverage and bank sentences; a supersedes line for sprint 10's 14 trials; and the Known limits. The reproduction ran on the desktop only: the planned laptop re-export was dropped (Moderator, 2026-11-29) |
| 8 | Tester + Audit ran the suites in sequence at `develop` `02b3913` (PR #36 merged) on 2026-11-29, Docker up, live DB untouched (`tmp/audit-02b3913/verdict.txt`). Results:<br>- **.NET:** Release build clean; unit 1,459/1,459; integration 214/214 (Testcontainers).<br>- **Python:** ruff, format and mypy strict clean. pytest 495 passed, 13 skipped, all 13 Qlib (optional per ADR-017). Job-queue and report SQL 16 passed against a throwaway database.<br>- **Frontend:** vitest `--maxWorkers=1` 318/318 in 29 files, `Console.test.tsx` passed. Lint, typecheck and build clean; `npm audit --audit-level=high` 0.<br>- **C++:** CI only, push run `46234964954` at `02b3913`, ubuntu and windows success; every other CI job passed too |
| 9 | Sprint 11 stretch: calibration/EV (PR #14, #17, #21) and the `RUNS` view (PR #15) are merged on `develop` (`3502147`, `2c6bbcd`, `3801a6b` and `7d0b7fa` are ancestors of `02b3913`). Alpha158 and the Qlib run mapper were moved out of Phase 7 (Moderator, 2026-11-02) |

## Known limits that do not block Phase 7

- `liquidity_20` is not evaluated and not in the Phase 7 report (Moderator,
  2026-10-28). CafeF bars carry no turnover (0 of 22,545 daily bars since
  2024), so the feature is absent at every rebalance. It stays in the catalogue
  and comes back when a source reports turnover. If a request still names it,
  its pairs in the `factor_correlation` run are absent (it has no values), and
  the report says so rather than leaving them out silently.
- About 26 monthly cross-sections of at most 30 names; every result is
  exploratory (ADR-033 §5).
- No sector-neutral transform: the dataset carries no point-in-time sector
  (ADR-035 §3).
- No t-statistic for decay horizons longer than the rebalance (ADR-036 §3).
- Treasury-share bias and the 24 hand-transcribed VSDC rows behind eight names'
  share counts (ADR-030, ADR-032).
- GAS value and quality read correctly only after the P1 re-import (sprint 9,
  `evidence/sprint-9.md`); until then GAS `value_ep` and `quality_roe` are
  a stated limit.
- Sprint 11.6 limits, set out in full in the report:
  - The vendor share is 0 inside this window, by fetch dating (ADR-038).
  - VNM has no fiscal-2026 quarterly IDS report.
  - The IDS Q3 reports lag.
  - `volatility_60` covers 27 names at 3 rebalances and 21 at 3. This is unchanged from sprint
    10, and the Moderator accepted it on 2026-11-29.
  - The dataset id and version were reused.
  - The worker image records no code commit.
  - The reproduction ran on one machine only.

## Closing

**Sprint 11.6 (2026-11-29).** All nine criteria have evidence; criteria 1, 4, 5, 7, 8 and 9
were re-evidenced at the sprint 11.6 close (above). The operator declared **Phase 7 complete on
2026-12-08** and opened Phase 8 (sprints 12–13, `sprint-12-13-plan.md`).
