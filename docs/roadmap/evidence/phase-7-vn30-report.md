# VN30 factor report — Phase 7 (first look, exploratory)

Written by QA + QC on 2026-10-28 for Phase 7 DoD criterion 7, and refreshed on
2026-11-29 in sprint 11.6 from the experiment `phase-7-vn30-s11` alone. Every
number in the tables below was rendered by `tools/phase-7/phase7.py`. Nobody
typed a number by hand.
- `phase7.py runs` read the run store in one read-only transaction.
- `phase7.py tables` rendered the per-feature, decay, correlation and run-id
  tables from that output.
- `phase7.py vendor-shares` rendered the vendor share from the dataset build
  alone.

Tester + Audit re-derived the tables before this report merged: PASS
(`tmp/audit-11.6/verdict.txt`; `tmp/` is git-ignored).
- The `phase7.py tables` output is byte-identical to the block below, with CR stripped.
- 288 cells taken from the run metrics matched, with 0 mismatches.
- 126 cells recomputed independently from the dataset copy (hash `2fa73691…`) matched, with
  0 mismatches.
- The five |t| > 2 cells were re-derived both ways.

> Window 2024-08-05 to 2026-07-20: 24 rebalances, 30-30 names (median 30). The
> request runs to 2026-09-17, which is inside the VN30 membership coverage. The
> last rebalance is 2026-07-20 because each label needs 21 sessions after it.
> The sample is at most about 26 monthly cross-sections of at most 30 names;
> results on it are exploratory (ADR-033 §5).

**This report supersedes sprint 10's.** Sprint 10's 14 trials ran on dataset
`0e7d28336af399e1` v1, schema 5, content hash `f5c7793a…`, in experiment
`phase-7-vn30`. Those trials are superseded by the 14 trials below, which ran
on `0e7d28336af399e1` v1, schema 7, content hash `2fa73691…`. Every
per-feature and decay number below is equal to sprint 10's, to the printed
digits. The correlation table differs because it is now taken under `raw`;
sprint 10 took it under `wz-1`.

## How to read the numbers

**Fourteen configurations were tried, so `trial_count` = 14 for every number in
this report.** The t-statistics are printed beside the means, but **no t here is
a significance test.** Each t ignores the other 13 trials, and with 14 trials a
|t| above 2 somewhere is expected by chance. Five t values in the tables have
|t| above 2:
- size's rank IC under both transforms;
- size's IC under `wz-1`;
- quality_roe's spread under both transforms.

These five are read under the same rule as every other number. Factors are
listed in catalogue order, not ranked, and this report does not call any of them
better than another.

## The data and the runs

| | |
| --- | --- |
| Request | `docs/roadmap/evidence/phase-7-vn30-request.json` (ADR-034): all 8 catalogue features, rebalance every 21 sessions, label close t to close t+21, adjusted. It equals sprint 9's request except for `to`. |
| Configurations | 7 features × {`raw`, `wz-1`} (ADR-035); quantiles 5; decay horizons 5, 10, 21, 42, 63 |
| How run | Through the job queue: every run has a `job_id`. |
| First submission | All 15 jobs of the first submission failed in the queue with "No handler for job kind", because the quant-worker image was stale (built 2026-10-11). No handler took a job and no run was recorded, so none of them is a trial (ADR-036 §5). The image was rebuilt from develop @`6c94676` and the jobs were resubmitted. |
| Code | The tables print `None` because the worker image records no commit. Every run, the reproduction included, ran on the image built from develop @`6c94676` on 2026-11-29. |
| Reproduction | `f9e50f62-…` reproduces trial 1 (`6f7a70ea-…`): status succeeded, all 29 metrics equal, no trial index. |
| Correlation | `phase-7-vn30-s11-correlation`, its own experiment, so it is not one of the 14 |

`liquidity_20` is not evaluated (Moderator, 2026-10-28; see Known limits).

"names (mean)" is the mean number of names with a feature value per rebalance,
out of 30. Turnover has 23 periods because the first rebalance has no previous
holding. Decay at h = 21 equals the main rank IC exactly. **There is no
t-statistic for h > 21** (ADR-036 §3): the labels overlap, so their ICs are
autocorrelated. A rebalance whose t + h passes the last session is dropped,
which is why h = 42 has 23 periods and h = 63 has 22. The `liquidity_20`
correlation pairs are absent, with 0 periods, because the feature has no value
at any rebalance.

**`trial_count` = 14 for every number in these tables.**

| | |
| --- | --- |
| Dataset | `0e7d28336af399e1` v1, schema 7, content hash `2fa736916d1cc6ed393cefa3464333a7cbc97f1cea8ff05110ba109995295c23` |
| Experiment | `phase-7-vn30-s11`: 15 runs, made of 14 trials and 1 reproduction; latest `trial_count` 14; 0 failed; 0 without a job |
| Correlation | `phase-7-vn30-s11-correlation`: 1 run; 0 failed; 0 without a job |
| Code | `None` |

## Per feature

### `raw`

| trial | feature | names (mean) | rank IC mean | t | IC mean | t | spread mean | t | turnover mean | periods (IC / spread / turnover) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | momentum_12_1 | 29.9 | +0.0784 | +1.30 | +0.1107 | +1.56 | +0.0177 | +0.99 | 0.1986 | 24 / 24 / 23 |
| 3 | momentum_6_1 | 30.0 | +0.0425 | +0.76 | +0.0927 | +1.42 | +0.0104 | +0.74 | 0.3333 | 24 / 24 / 23 |
| 5 | volatility_60 | 28.5 | -0.0564 | -0.90 | -0.0537 | -0.76 | -0.0087 | -0.61 | 0.3036 | 24 / 24 / 23 |
| 7 | size | 26.4 | +0.1083 | +2.07 | +0.1191 | +1.97 | +0.0228 | +1.32 | 0.0609 | 24 / 24 / 23 |
| 9 | value_ep | 21.7 | +0.0571 | +1.02 | +0.0486 | +0.86 | +0.0066 | +0.35 | 0.1341 | 24 / 24 / 23 |
| 11 | value_bp | 26.4 | +0.0800 | +1.37 | +0.0888 | +1.49 | +0.0174 | +1.08 | 0.1739 | 24 / 24 / 23 |
| 13 | quality_roe | 20.6 | -0.0724 | -1.16 | -0.1038 | -1.58 | -0.0438 | -2.58 | 0.0906 | 24 / 24 / 23 |

### `wz-1`

| trial | feature | names (mean) | rank IC mean | t | IC mean | t | spread mean | t | turnover mean | periods (IC / spread / turnover) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | momentum_12_1 | 29.9 | +0.0777 | +1.29 | +0.0936 | +1.31 | +0.0177 | +0.99 | 0.1986 | 24 / 24 / 23 |
| 4 | momentum_6_1 | 30.0 | +0.0399 | +0.71 | +0.0611 | +0.97 | +0.0104 | +0.74 | 0.3333 | 24 / 24 / 23 |
| 6 | volatility_60 | 28.5 | -0.0567 | -0.90 | -0.0588 | -0.85 | -0.0087 | -0.61 | 0.3036 | 24 / 24 / 23 |
| 8 | size | 26.4 | +0.1083 | +2.05 | +0.1204 | +2.04 | +0.0228 | +1.32 | 0.0609 | 24 / 24 / 23 |
| 10 | value_ep | 21.7 | +0.0567 | +1.01 | +0.0486 | +0.86 | +0.0066 | +0.35 | 0.1341 | 24 / 24 / 23 |
| 12 | value_bp | 26.4 | +0.0800 | +1.37 | +0.0888 | +1.49 | +0.0174 | +1.08 | 0.1739 | 24 / 24 / 23 |
| 14 | quality_roe | 20.6 | -0.0742 | -1.19 | -0.1063 | -1.62 | -0.0438 | -2.58 | 0.0906 | 24 / 24 / 23 |

## Decay: mean rank IC (periods)

### `raw`

| feature | h=5 | h=10 | h=21 | h=42 | h=63 |
| --- | --- | --- | --- | --- | --- |
| momentum_12_1 | +0.0071 (24) | -0.0079 (24) | +0.0784 (24) | +0.0708 (23) | +0.0819 (22) |
| momentum_6_1 | +0.0329 (24) | -0.0440 (24) | +0.0425 (24) | +0.0790 (23) | +0.0866 (22) |
| volatility_60 | -0.0670 (24) | +0.0317 (24) | -0.0564 (24) | -0.1017 (23) | -0.0913 (22) |
| size | +0.0318 (24) | +0.0303 (24) | +0.1083 (24) | +0.0940 (23) | +0.1178 (22) |
| value_ep | +0.0584 (24) | +0.0988 (24) | +0.0571 (24) | +0.1111 (23) | +0.1186 (22) |
| value_bp | +0.0541 (24) | +0.0765 (24) | +0.0800 (24) | +0.1223 (23) | +0.1443 (22) |
| quality_roe | -0.0785 (24) | -0.0325 (24) | -0.0724 (24) | -0.0716 (23) | -0.1401 (22) |

### `wz-1`

| feature | h=5 | h=10 | h=21 | h=42 | h=63 |
| --- | --- | --- | --- | --- | --- |
| momentum_12_1 | +0.0062 (24) | -0.0089 (24) | +0.0777 (24) | +0.0695 (23) | +0.0812 (22) |
| momentum_6_1 | +0.0311 (24) | -0.0473 (24) | +0.0399 (24) | +0.0756 (23) | +0.0823 (22) |
| volatility_60 | -0.0683 (24) | +0.0302 (24) | -0.0567 (24) | -0.1024 (23) | -0.0907 (22) |
| size | +0.0312 (24) | +0.0305 (24) | +0.1083 (24) | +0.0928 (23) | +0.1177 (22) |
| value_ep | +0.0582 (24) | +0.0988 (24) | +0.0567 (24) | +0.1108 (23) | +0.1180 (22) |
| value_bp | +0.0541 (24) | +0.0765 (24) | +0.0800 (24) | +0.1223 (23) | +0.1443 (22) |
| quality_roe | -0.0809 (24) | -0.0351 (24) | -0.0742 (24) | -0.0741 (23) | -0.1425 (22) |

## Correlation between features

The mean of the per-rebalance Spearman correlations under `raw` (not pooled), with its period count, in name order.

| pair | mean | periods |
| --- | --- | --- |
| liquidity_20 / momentum_12_1 | absent | 0 |
| liquidity_20 / momentum_6_1 | absent | 0 |
| liquidity_20 / quality_roe | absent | 0 |
| liquidity_20 / size | absent | 0 |
| liquidity_20 / value_bp | absent | 0 |
| liquidity_20 / value_ep | absent | 0 |
| liquidity_20 / volatility_60 | absent | 0 |
| momentum_12_1 / momentum_6_1 | +0.6487 | 24 |
| momentum_12_1 / quality_roe | -0.0723 | 24 |
| momentum_12_1 / size | +0.3107 | 24 |
| momentum_12_1 / value_bp | +0.0000 | 24 |
| momentum_12_1 / value_ep | -0.0461 | 24 |
| momentum_12_1 / volatility_60 | +0.3557 | 24 |
| momentum_6_1 / quality_roe | -0.1120 | 24 |
| momentum_6_1 / size | +0.2818 | 24 |
| momentum_6_1 / value_bp | -0.0759 | 24 |
| momentum_6_1 / value_ep | -0.1166 | 24 |
| momentum_6_1 / volatility_60 | +0.3618 | 24 |
| quality_roe / size | +0.1601 | 24 |
| quality_roe / value_bp | -0.0538 | 24 |
| quality_roe / value_ep | +0.4801 | 24 |
| quality_roe / volatility_60 | -0.2588 | 24 |
| size / value_bp | -0.2128 | 24 |
| size / value_ep | -0.1155 | 24 |
| size / volatility_60 | +0.0153 | 24 |
| value_bp / value_ep | +0.7718 | 24 |
| value_bp / volatility_60 | -0.1109 | 24 |
| value_ep / volatility_60 | -0.2304 | 24 |

## Run ids

| trial | feature | transform | run id | status | commit |
| --- | --- | --- | --- | --- | --- |
| 1 | momentum_12_1 | raw | `6f7a70ea-44c4-4428-b6c8-5eae93493011` | succeeded | `None` |
| 2 | momentum_12_1 | wz-1 | `5e3bed71-ff2e-42e0-83fd-b6d506a6ae2f` | succeeded | `None` |
| 3 | momentum_6_1 | raw | `4ae3d3f1-d853-4853-abb1-157efbfa7e78` | succeeded | `None` |
| 4 | momentum_6_1 | wz-1 | `3b9572e7-f7e3-4084-aa76-ef97184c9569` | succeeded | `None` |
| 5 | volatility_60 | raw | `a386ebbc-b9cd-4db6-8521-3a279722a75e` | succeeded | `None` |
| 6 | volatility_60 | wz-1 | `6c28d03d-2bf3-46f4-ad69-30c14141d476` | succeeded | `None` |
| 7 | size | raw | `8dfbabbd-6579-4c38-8c1d-186413bf7ef1` | succeeded | `None` |
| 8 | size | wz-1 | `fc289d0c-c7e4-4c6c-a963-f911c6d5757d` | succeeded | `None` |
| 9 | value_ep | raw | `a046061e-35b2-45d5-9dbc-018d92970673` | succeeded | `None` |
| 10 | value_ep | wz-1 | `8d63bd99-69c1-4916-a8a2-398df2075f9a` | succeeded | `None` |
| 11 | value_bp | raw | `2bea8bdd-7b69-42aa-8768-a734dfd1262f` | succeeded | `None` |
| 12 | value_bp | wz-1 | `4f60e8b8-87a1-4f2d-b8f9-5c6b17b8f126` | succeeded | `None` |
| 13 | quality_roe | raw | `7d34a324-713f-4b9f-9672-e932d21baffc` | succeeded | `None` |
| 14 | quality_roe | wz-1 | `724701db-58d6-4570-9f69-d0b84649add9` | succeeded | `None` |
| — | momentum_12_1 | raw | `f9e50f62-f6f0-4044-954f-eda12c281681` | succeeded, reproduces trial 1 | `None` |

## Vendor share per value feature

Dataset `0e7d28336af399e1` v1, schema 7, content hash `2fa736916d1cc6ed393cefa3464333a7cbc97f1cea8ff05110ba109995295c23`; 0 of 13870 fundamentals rows rest on a vendor value (ADR-038).

| feature | inputs | vendor share |
| --- | --- | --- |
| size | shares, close_raw | 0.0000 |
| value_ep | eps_ttm, close_raw | 0.0000 |
| value_bp | book_value_per_share, close_raw | 0.0000 |
| quality_roe | roe | 0.0000 |

**The vendor share is 0 for every value feature, by design.** ADR-038 dates a
vendor line at its fetch and never back-dates it. The import fetched every
vendor line on or after 2026-11-22, and the latest read instant in this build is
2026-09-17. So no vendor value is known at any session of this window. Any
labelled dataset built now has the same share until rebalances after
2026-11-22 have a full 21-session label. The 11.6 import serves reads after
that date. It changes no number in this report.

## Coverage

These are counts of names out of 30 per rebalance, from the build.
- **Price features:**
  - `momentum_6_1` covers 30 at every rebalance.
  - `momentum_12_1` covers 29 at 2026-02-11, 2026-03-19 and 2026-04-17, and 30
    elsewhere.
  - `volatility_60` covers 27 at 2025-05-14, 2025-06-12 and 2025-07-11, and 21
    at 2025-09-11, 2025-10-10 and 2025-11-10. It covers 30 elsewhere. ADR-033
    makes the feature absent on any missing bar in its 60-session window. The
    Moderator accepted this as a known limit on 2026-11-29.
- **Value and quality from the first 2026Q1 balance sheets** (rebalances
  2026-04-17 to 2026-07-20), all at or above the 18-of-30 bar:
  - `value_ep` 23, 23, 23, 22;
  - `value_bp` 27, 27, 27, 26;
  - `quality_roe` 23, 23, 23, 23;
  - `size` 27, 27, 27, 26.
  These rest on as-filed IDS values alone (vendor share 0, above). The 2026
  boundary is a data change, not a factor result.
- **Banks.** VN30 holds 12 banks. On 2026-11-22, 9 of them had fiscal-2026
  IDS reports without values: 27 reports in all. ADR-038 fills only non-bank
  forms, so a bank's value and quality features rest on the filed forms alone.
- **The mean coverage is the same as sprint 10's** for every evaluated feature
  (the "names (mean)" column).

## Known limits

- **The sample is small.** 24 rebalances of at most 30 names, so every result is
  exploratory.
- **No vendor value is in this window** (above). The fiscal-2026 non-bank values
  that ADR-038 adds are fetch-dated 2026-11-22 or later. Inside this window,
  value and quality late in 2026 still rest on the IDS forms alone.
- **VNM:** IDS holds no fiscal-2026 quarterly report for VNM, only a
  half-year one, and ADR-038 joins vendor values to quarterly reports only. So
  VNM's 2026 quarters were refused at import (NoDisclosureRecord), and its
  value and quality features get no 2026 fill. IDS also holds no 2025Q2
  quarterly report for VNM. That gap is older than 11.6.
- **IDS lag:** IDS held no 2026Q3 quarterly report for any imported name at the
  import, so every 2026Q3 vendor period was refused. This window ends before
  2026Q3 matters.
- **`volatility_60` coverage dips** to 27 at 3 rebalances and to 21 at 3 (above).
  This is unchanged from sprint 10.
- **`liquidity_20` is out** (Moderator, 2026-10-28). CafeF reports no turnover,
  0 of 22,545 daily bars since 2024. The request still names it, so its 7
  correlation pairs come out absent.
- **GAS:** `value_ep` and `quality_roe` are absent for GAS at every session.
  GAS has no 2025Q1–Q3 forms, and its 2026 forms are Circular 99 with no values.
  A quarter's profit is derived from year to date, so 2025Q4 breaks too.
- **Coverage is under 30.** Value and quality features cover about 21–26 names
  per rebalance on average, so they are not compared on the same names as the
  price features.
- **Dataset id and version reused.** Sprint 10's build (schema 5, content hash
  `f5c7793a…`) also carried `0e7d28336af399e1` v1. It was not in the dataset
  volume when this build was exported, so the export numbered the new build v1
  again. Every run records its own content hash, and a reproduce refuses a build
  whose hash differs. So nothing mixes the two builds. But sprint 10's runs can
  no longer be reproduced from the volume.
- **One machine.** The laptop re-export and reproduction were dropped
  (Moderator, 2026-11-29). The only reproduction is the one above, on the
  desktop.
- **No code commit recorded.** The worker image records no commit, so a run's
  code is known only from the build note above.
- **No sector-neutral transform.** The dataset carries no point-in-time sector
  (ADR-035 §3), so a factor that only sorts sectors shows up as a factor.
- **No decay t-statistic beyond the rebalance horizon** (ADR-036 §3).
- **Treasury-share bias** understates E/P and B/P and overstates size
  (ADR-030). The share counts of eight names rest on 24 VSDC rows read by hand
  (ADR-032).
- **Frictionless.** Returns are close to close, with no costs, price bands, lot
  sizes or T+2.5. This is not a backtest; that is Phase 8.
- **No multiple-testing adjustment** is applied here (Phase 8 brings the
  Deflated Sharpe Ratio and PBO on top of `trial_count`).

## Import record (sprint 11.6, ADR-038)

This section holds counts only, and no figure.
- The Vietcap statements import ran on the desktop on 2026-11-22, under the
  Moderator's approval: first a one-name trial, then the remaining names.
- It read 42 filings (14 non-bank names × 3 quarters). It joined vendor values
  to 26 held IDS reports and recorded 130 vendor lines. It restated 0, and
  counted 0 late, 0 dropped and 0 withheld.
- It refused 16 filings, every one NoDisclosureRecord: 14 for 2026Q3 and 2 for
  VNM's 2026Q1 and 2026Q2.
- A second run wrote 0 lines and refused the same 16 filings.
- Checks passed:
  - 0 vendor lines on a filed report;
  - 0 vendor lines on a filed line key;
  - 0 vendor lines on a financial-sector template;
  - 0 vendor lines dated before the import;
  - 13 instruments with vendor lines, all VN30 members;
  - 130 vendor lines before and after the second run.
- Snapshots: S1 `20261122-1136-desktop-s1` was taken before the import, and S2
  `20261129-1234-desktop-s2` before the runs. S3 `20261129-1240-desktop-s3` was taken after
  them. S2 and S3 are on the desktop's disk, because the stick was not in use.

## Reproduce

Any run in the run-id table can be re-executed with `pqt research reproduce
<run>`. That re-runs it from its record against the same build, and the build's
content hash is checked first. To render the tables again:
1. Run `tools/phase-7/phase7.py runs --experiment phase-7-vn30-s11`.
2. Run `phase7.py tables` on its output.
3. Run `phase7.py vendor-shares` on the build for the vendor share.
On Windows, set `PYTHONIOENCODING=utf-8` first.
