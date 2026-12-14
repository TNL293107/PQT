# Personal Quantitative Trading & Market Intelligence Terminal

A Bloomberg-inspired quantitative research and trading workstation for the
**Vietnam market** (HOSE, HNX, UPCOM), built as a long-term personal
engineering project.

[![CI](https://github.com/TNL293107/PQT/actions/workflows/ci.yml/badge.svg)](https://github.com/TNL293107/PQT/actions/workflows/ci.yml)

---

## Current status

```
Phase 0–4                     COMPLETE
Research Foundation Upgrade   COMPLETE      ← Gates A and B passed 2026-10-11
Phase 5                       COMPLETE      ← Market Intelligence Terminal, declared 2026-10-13
Phase 6                       COMPLETE      ← point-in-time fundamentals, declared 2026-10-22
Phase 7                       COMPLETE      ← factor research platform, declared 2026-12-08
Phase 8                       IN PROGRESS   ← backtesting and research validation, sprints 12–13
Phase 9–20                    PLANNED
```

|              |                                                              |
| ------------ | ------------------------------------------------------------ |
| **Complete** | Phases 0–7, and the Research Foundation Upgrade (U1–U10)      |
| **Current**  | Phase 8 — sprints 12 and 13 code complete; the first real backtest and the Phase 8 report are next ([sprint plan](docs/roadmap/sprint-12-13-plan.md)) |
| **Runs**     | `docker compose up --build` — four services, health-gated     |
| **Tests**    | 1,537 unit, 215 integration, 318 React, 740 Python (14 skipped) (2026-12-14, CI on `develop`) |
| **Licence**  | Proprietary. Public to read, not to reuse.                    |

**The caveat that mattered, and where it now stands.** Phases 2–4 were built,
tested and reviewed long before they had processed a real Vietnamese price, and
for most of that time the only market data here was a six-session synthetic
series for a ticker listed on no venue:

```
Implemented + tested   ≠   Empirically validated with real market data
```

As of **16 September 2026 that gap is closed for the price and adjustment
path.** Raw daily `FPT` bars are ingested from CafeF, the two entitlements that
went ex on 27 May 2016 — a 1,000₫ cash dividend and a 20:3 stock dividend — are
recorded, and the engine accounts for the −13.68% gap they caused: the
`PriceLimitBreach` the quality inspector raised from the real bars is explained,
and the adjusted series agrees with CafeF's own to within its quoting precision.
It cost one real bug, in a discontinuity check that read one action at a time.

**VN30 membership is real** for August 2024 to September 2026, transcribed from
HOSE's review tables, and a real universe has been exported end to end: raw
CafeF bars for its 32 names, five more entitlements found from price-limit
breaches and explained, and a point-in-time dataset holding exactly 30 members
on every session across the 3 August 2026 review
([ADR-024](docs/architecture/decisions/ADR-024-point-in-time-dataset-membership.md)).
**Gate A passed on 11 October 2026**, declared by the operator on that
evidence. **Gate B passed the same day** — the Python research layer, the
job boundary, the experiment store with reproduction, research storage and
the optional Qlib adapter — and with it the Research Foundation Upgrade is
complete. See the [canonical roadmap](docs/roadmap/pqt-roadmap-v2.md).

**What exists.** Liveness and readiness endpoints that probe PostgreSQL and
Redis for real; a complete instrument master — identity and listing lifecycle,
a two-level sector taxonomy, identifier aliases, and a provider import pipeline
that makes every vendor's spelling of a security reach one canonical ID;
search, symbol resolution, paging and a read-only instrument API; a market data
ingestion pipeline with validation, deduplication, retained raw payloads,
resume checkpoints and an audit record for every attempt including the ones
that did nothing; data-quality rules that measure a series against the venue's
price band and its trading calendar, and record what they find rather than
correcting it; corporate actions with adjusted prices applied as a factor on
read, so the raw series is never rewritten; an append-only observation history
for bars and a `knownAsOf` read over it, so a series can be read as this system
believed it at a past instant; append-only universe membership with an as-of
constituent read, where a date nobody sourced answers *unknown* rather than
returning an empty index; the canonical dataset export with manifests and
hashes, and a Python research layer that runs point-in-time factor research
as queued jobs and records every run reproducibly. And a terminal (Phase 5,
[ADR-026](docs/architecture/decisions/ADR-026-market-intelligence-terminal.md)):
a console speaking the CLI's command language, with a candlestick price chart
(`FPT GP`), a coverage registry that tells *held* from *not held* from *not
measured* (`FPT COV`), market breadth over a universe's point-in-time members on
adjusted closes (`breadth VN30`), and watchlists and saved workspaces (`wl`,
`ws`). Every one of them is the same application-layer query the API and the
CLI call. All of it covered by tests that run against real containers, not
mocks.

Since then, point-in-time fundamentals (Phase 6) and a factor research platform
(Phase 7) have been added: labelled datasets, versioned cross-sectional
transforms, a queued factor-evaluation job, probability calibration and
expected value, all recorded as counted, reproducible trials.

**What does not exist.** News, screening, a backtester (built; no real-data run yet), portfolio,
risk, orders, broker integration, AI. Two qualifications matter more than the
list. Real data is narrow: daily CafeF bars for the VN30 names, VN30 membership
from August 2024, and the entitlements found so far — history before a name's
admission is mostly absent. And the API writes nothing but the operator's own
watchlists and workspaces, behind an operator key
([ADR-027](docs/architecture/decisions/ADR-027-operator-write-path.md)); market
data still changes only through the CLI and the host's scheduled ingestion,
until authentication arrives in Phase 19.

## Current work — sprints 12 and 13, Phase 8

**Phase 8 — backtesting and research validation, opened 2026-12-08**
([plan](docs/roadmap/sprint-12-13-plan.md)). Sprint 12 builds an event-driven
backtester under Vietnamese market rules: next-open fills, T+2, lots, locked
limits and costs ([ADR-039](docs/architecture/decisions/ADR-039-backtester-semantics.md)).
Sprint 13 adds walk-forward, out-of-sample, perturbation, regimes, the
Deflated Sharpe Ratio and PBO, each proven first on synthetic overfit and genuine
controls ([ADR-040](docs/architecture/decisions/ADR-040-research-validation.md)).
Both run as queued, recorded jobs; a validation is reproduced from its record, a backtest by resubmitting it. **The code for both sprints is
merged (2026-12-14).** Next: the first real backtest on the price features, on the
machine that holds the database, and the Phase 8 report. On about 24 monthly
rebalances of at most 30 names, every result is exploratory.

**Phase 7 — factor research platform, complete**, declared by the operator on
8 December 2026 against its [definition of done](docs/roadmap/phase-7-definition-of-done.md).
The [VN30 factor report](docs/roadmap/evidence/phase-7-vn30-report.md) is
generated from 14 recorded trials on a schema 7 dataset, with the trial count
beside every number and no ranking by significance.

## Phase 6 — sprints 6 to 8, point-in-time fundamentals (complete)

**Phase 6 — sprint 6 items complete 2026-10-19.** Its source is settled in
[ADR-029](docs/architecture/decisions/ADR-029-fundamentals-source.md). The
SSC's disclosure system (IDS) dates every filing and carries the issuer's own
values for banks and, up to fiscal 2025, for non-financial companies. The
first import is 33 VN30 names; securities firms and insurers wait.

| # | Item | State |
| --- | --- | --- |
| 6.1 | ADR-029: fundamentals source and licence | ✅ accepted 2026-10-13, after checking terms, coverage and templates |
| 6.2 | Domain model: reports with `known_from_utc`, statement lines with an append-only reading history | ✅ `financial_reports`, `statement_lines` |
| 6.3 | Provider and import pipeline: IDS collector, normaliser, `pqt fundamentals import` | ✅ FPT 2022: 12 reports, 3,728 lines, idempotent on re-read |
| 6.4 | As-of read: `IFundamentalsReader`, `pqt fundamentals as-of` | ✅ a later filing and a later restatement are absent; FPT FY2021 read live before and after its audit |
| 6.5 | Real import: 33 VN30 names, from fiscal 2022 | ✅ 2026-10-19: 1,602 filings; re-imported 2026-10-20 after sprint 7 B0 (IDS shows one form per issuer and period; typed units): 1,580 reports (743 with values, 690 withheld as another filing's form), 236,398 lines; 22 refused and listed (LPB states no scope; issuers' wrong fiscal years); known IDS gaps: STB, GVR, HPG's consolidated 2022Q2 and 2022 half year, VNM's 2025Q2 and half year (ADR-029) |

Sprint 7 work drafted ahead of the room's plan agreement; it is a proposal until the plan is agreed (operator, 2026-10-18):

| # | Item | State |
| --- | --- | --- |
| 7.1 | Point-in-time ratios ([ADR-030](docs/architecture/decisions/ADR-030-point-in-time-ratios.md)): EPS (TTM), P/E, P/B, ROE, dividend yield on an action-adjusted share count | drafted (unpushed), pending agreement |
| 7.2 | Surfaces: console `FA`, `GET /instruments/{id}/ratios` and `/fundamentals`, coverage registry Fundamentals row measured | drafted (unpushed), pending agreement |
| 7.3 | Dataset contract: fundamentals as of each session (manifest v4) | |
| 7.4 | Phase 6 definition of done | |

**Sprint 5 — data reach, complete.**

**Phase 5 — complete**, declared by the operator on 13 October 2026 against
its written definition of done, every criterion evidenced on the live stack
([roadmap](docs/roadmap/pqt-roadmap-v2.md#phase-5--where-it-stands)). Sprint 4
closed it: one quote service shared by breadth and watchlists, tick-rounded
ex-date references, venue-wide breadth, and the exchange calendar back to 2016.

Sprint 5, by the [sprint plan](docs/roadmap/sprint-plan.md), widens real data
before Phases 6–8 build on it:

| # | Item | State |
| --- | --- | --- |
| 5.1 | Raw CafeF history from July 2023 for every VN30 name, up to its admission | ✅ 36 names |
| 5.2 | Every price-limit breach in that span accounted for | ✅ 31 of 31: 23 entitlements (VSD), 10 venue history, 2 CafeF errors |
| 5.3 | VN30 re-exported with `--history 253` | ✅ 30 of 30 scored at every rebalance, VPL excepted until it has a year of prices; IC +0.081, t 1.33 over 24 rebalances |
| 5.4 | Venue history ([ADR-028](docs/architecture/decisions/ADR-028-venue-history.md)) | ✅ BSR and MCH recorded; each session judged on its own venue |
| 5.5 | Reproduction | ✅ a recorded run reproduces identically; the old runs were lost with the old machine's database |

**Research Foundation Upgrade — complete.** Ten workstreams between Phase 4 and
Phase 5 made the Phase 0–4 data architecture empirically valid and laid the
research foundation. Gate A (U1–U5 plus real-data validation) and Gate B
(U6–U10) both passed on 11 October 2026.

| | Workstream | Gate |
| --- | --- | --- |
| **U1** | Temporal / point-in-time correctness | A |
| **U2** | Universe & survivorship correctness | A |
| **U3** | Real Vietnamese data provider integration | A |
| **U4** | Adjustment & announcement awareness | A |
| **U5** | Canonical dataset contract | A |
| **U6** | Quant research abstraction layer | B |
| **U7** | Research storage | B |
| **U8** | Qlib research adapter | B |
| **U9** | Experiment tracking & reproducibility | B |
| **U10** | Python / .NET research boundary | B |

The [canonical roadmap](docs/roadmap/pqt-roadmap-v2.md) sets out all twenty-one
phases, both gates, and what each one has to deliver.

---

## Goals

Build the closed loop that separates a research platform from a chart viewer:

```
market data → research → signal → backtest → risk → execution → monitoring
     ▲                                                              │
     └──────────────────── analysis feeds the next hypothesis ──────┘
```

The system is data-first. The terminal UI is a view onto the domain, not the
place behaviour lives — a chart on top of a model that cannot tell one
provider's spelling of `FPT` from another's is worth nothing.

## Architecture

```
                        ┌───────────┐
                        │  Browser  │
                        └─────┬─────┘
                              │
                    ┌─────────▼──────────┐
                    │  Frontend (nginx)  │   React 19 + TypeScript
                    │  :3100             │
                    └─────────┬──────────┘
                              │  /health, /health/ready
                    ┌─────────▼──────────┐
                    │  Backend API       │   ASP.NET Core 10
                    │  :8080             │   Modular monolith
                    └─────────┬──────────┘
              ┌───────────────┴───────────────┐
              ▼                               ▼
     ┌─────────────────┐            ┌──────────────────┐
     │   PostgreSQL    │            │      Redis       │
     │   :5432         │            │      :6379       │
     └─────────────────┘            └──────────────────┘

     ┌─────────────────┐            ┌──────────────────┐
     │  Python quant   │            │   C++ engine     │
     │  (toolchain)    │            │   (toolchain)    │
     └─────────────────┘            └──────────────────┘
```

A **modular monolith**, not microservices — see
[ADR-001](docs/architecture/decisions/ADR-001-modular-monolith.md). The Python
and C++ layers build and test independently but are not yet wired to the
backend; establishing them before there is pressure to use them is the point of
Phase 0.

## Technology stack

| Layer       | Technology                                       |
| ----------- | ------------------------------------------------ |
| Backend     | C# 14, ASP.NET Core 10 (LTS), EF Core 10          |
| Frontend    | React 19, TypeScript 6, Vite 8, Vitest            |
| Database    | PostgreSQL 17                                     |
| Cache       | Redis 8                                           |
| Quant       | Python 3.12+, pytest, ruff, mypy (strict)         |
| Performance | C++20, CMake, GoogleTest, CTest                   |
| Containers  | Docker Compose                                    |
| CI          | GitHub Actions                                    |

## Repository structure

```
.
├── .github/workflows/       CI for all four stacks
├── backend/                 ASP.NET Core modular monolith
│   ├── src/
│   │   ├── PersonalQuant.Api/              HTTP, middleware, health, OpenAPI
│   │   ├── PersonalQuant.Application/      use cases, ports
│   │   ├── PersonalQuant.Cli/              operator commands over the same ports
│   │   ├── PersonalQuant.Domain/           financial model
│   │   └── PersonalQuant.Infrastructure/   PostgreSQL, Redis, migrations
│   └── tests/               unit + integration
├── frontend/                React terminal
├── quant/                   Python research layer
├── cpp-engine/              C++ performance layer
├── data/                    schemas and fixtures (bulk data git-ignored)
├── docs/
│   ├── architecture/        overview, context, data policy, ADRs
│   ├── development/         local setup, operator CLI, backups, git workflow
│   └── roadmap/             canonical roadmap (v2)
├── docker-compose.yml
└── .env.example
```

## Quick start

```bash
cp .env.example .env
```

Edit `.env` and replace `CHANGE_ME` with a local password, then:

```bash
docker compose up --build
```

| Service    | URL                                |
| ---------- | ---------------------------------- |
| Terminal   | http://localhost:3100              |
| Liveness   | http://localhost:8080/health       |
| Readiness  | http://localhost:8080/health/ready |
| OpenAPI UI | http://localhost:8080/scalar/v1    |

Full instructions, including running services on the host for a faster edit
loop, are in [docs/development/local-setup.md](docs/development/local-setup.md).

## What actually works today

Everything in this list is implemented and covered by tests.

- **`GET /health`** — liveness. Touches no external dependency, so a database
  outage cannot cause a supervisor to restart a healthy process.
- **`GET /health/ready`** — readiness. Executes a real round-trip query against
  PostgreSQL and a `PING` against Redis, and reports each separately. Returns
  503 when a dependency is unavailable, and discloses no host, port, user or
  driver detail while doing so.
- **Ingestion series lock (U7)** — Redis's job, and why it gates readiness.
  Every ingestion pass holds its instrument and resolution in Redis for the
  length of the pass, so the scheduled host and `pqt ingest` cannot race on one
  checkpoint and one set of bars. A pass that finds the series held is recorded
  as skipped; one that cannot reach Redis does not ingest and is recorded as
  failed. See the amendment to
  [ADR-003](docs/architecture/decisions/ADR-003-redis.md).
- **EF Core migration pipeline** — a baseline migration creates the `quant`
  schema and the migrations history table.
- **Instrument master (Phase 1, workstream 1)** — `Exchange` and `Instrument`
  aggregates with strongly-typed identity, value objects instead of bare
  strings, and a listing lifecycle that rejects every illegal transition.
  Ticker uniqueness is enforced per exchange over active instruments only, so
  a ticker released on delisting can be reissued without destroying the
  previous holder's history. Instruments are never deleted. See
  [ADR-009](docs/architecture/decisions/ADR-009-instrument-identity-and-ticker-lifecycle.md).
- **Sector and industry (Phase 1, workstream 2)** — a two-level taxonomy an
  instrument points into. It points at an industry and reaches its sector
  through it, so the two levels cannot disagree, and the link is nullable
  because an index is in no industry and an unmapped security is not the same
  thing as an unclassified one.
- **Identifier aliases and provider import (Phase 1, workstreams 3–5)** — the
  part that makes the master's promise true. An ISIN and a FIGI are validated
  by check digit and unique across the whole master; a provider symbol is
  unique only within the provider that issued it, and both are enforced by
  partial unique indexes rather than by convention. Import normalises a
  vendor's spelling — `FPT`, `FPT.HM`, `FPT:VN`, `HOSE:FPT` all resolve to one
  security — then deduplicates strongest-signal-first, records the spelling as
  an alias, and rejects rather than resolves a row whose identifiers and symbol
  disagree.
- **Instrument search (Phase 1, workstreams 6–7)** —
  `GET /instruments`, `GET /instruments/search?q=`,
  `GET /instruments/resolve?symbol=`, `GET /instruments/{id}` and
  `GET /instruments/{id}/related`. Matching folds Vietnamese diacritics and case, so
  `ngan hang` finds `Ngân hàng`. Ranking is deterministic and evaluated in the
  database: exact ticker, ticker prefix, exact name, name prefix, name
  contains. Symbol resolution reports ambiguity rather than guessing when a
  ticker is live on two venues. See
  [ADR-010](docs/architecture/decisions/ADR-010-instrument-search-and-security-context.md).
- **Market data ingestion (Phase 2)** — fetch, validate, normalise,
  deduplicate, persist, audit. A bar's identity is its instrument, resolution
  and opening instant, so deduplication is the primary key rather than a rule
  in the writer; prices are `numeric(18,6)` because a close that comes back a
  fraction different compounds into returns the market never produced. No
  provider is hard-coded — a CSV file source is the reference implementation,
  so the pipeline runs on a fresh clone without a licence. Raw payloads are
  retained so re-normalising is always possible, every attempt is audited
  including the skipped ones, and a checkpoint advances to the newest bar
  actually stored rather than to the end of the range that was asked for. See
  [ADR-011](docs/architecture/decisions/ADR-011-market-data-ingestion.md).
- **Data quality (Phase 3)** — the checks a single bar cannot answer. A
  session-to-session move is measured against the venue's own daily band —
  HOSE ±7%, HNX ±10%, UPCOM ±15% — because the exchange rejects orders outside
  it, so a larger move did not happen as printed. Missing and unexpected
  sessions are measured against the trading calendar. Findings are recorded and
  stay open until something accounts for them; nothing is corrected, and the
  bar is always kept. Every bar carries which rules produced it and which have
  checked it, so changing a rule is a query rather than a re-validation of
  everything. See
  [ADR-013](docs/architecture/decisions/ADR-013-data-quality-and-lineage.md).
- **Corporate actions and adjusted prices (Phase 4)** — eight action types,
  with rights issues and bonus shares first-class rather than dividend
  variants, because in this market they are routine and their maths is not a
  dividend's. An adjustment is a price multiplier and a share multiplier stored
  beside the bars, computed against the close of the last session before the
  ex-date and stamped with the action version it came from, so a restated ratio
  makes its factor stale by comparison rather than forcing a re-derivation of
  everything. **Raw bars are never rewritten** —
  `GET /instruments/{id}/bars` returns an adjusted series by default and says
  which it returned, and unadjusted is available labelled, alongside
  `GET /instruments/{id}/corporate-actions`. An action with no price before it
  is rejected rather than guessed. An action whose ex-date lands on an open
  price-limit finding closes it, which is what Phase 3 left this phase to do.
  See
  [ADR-014](docs/architecture/decisions/ADR-014-corporate-actions-and-adjusted-prices.md).
- **Point-in-time bar reads (U1, prices)** — `quant.bar_revisions`, an
  append-only observation history beside `quant.bars`. A stored bar and every
  later restatement each append a row carrying a half-open observation window,
  and `GET /instruments/{id}/bars?knownAsOf=` reads through it: the series as
  this system believed it at that instant, with a period first observed later
  absent rather than filled in from today's value. Omitted, the read is the
  current series and behaves exactly as it did before. `revision` is not used
  as a clock — it is the ordinal identity of a statement and carries no time,
  so it cannot answer what was known at an instant. **The prices are
  point-in-time; the corporate actions applied to them are not yet filtered by
  announcement date**, which is U4's, so an adjusted as-of read is not yet one
  research may rely on. See
  [ADR-018](docs/architecture/decisions/ADR-018-point-in-time-market-bars.md).
- **Universe membership (U2)** — `quant.universes`,
  `quant.universe_memberships` and `quant.universe_coverage_findings`.
  Membership is append-only over a half-open interval, so a review that removes
  one name and admits another counts each on exactly one side of the review
  date; re-entry is a second spell, and the gap between the two stays visible
  to an as-of read. Overlap is refused by a `gist` exclusion constraint over a
  `daterange` rather than by the importer, and an interval covering no session
  by a check constraint. A universe records the span it *claims* to know
  separately from its rows, so a date nobody sourced answers **unknown** — and
  an unknown answer has no member list to read, because an empty list is the
  shape the survivorship bug takes. The gap is also written down: an unsourced
  universe carries an open coverage finding. Imported from CSV, and **no real
  index membership is seeded**. See
  [ADR-020](docs/architecture/decisions/ADR-020-universe-membership-and-coverage.md).
- **Terminal security search** — `Ctrl+K`, type, arrow, `Enter`. Sets the
  terminal's current security, which every later module reads by canonical
  identifier rather than by ticker.
- **Terminal system status page** — live per-service state with real loading
  and error handling.
- **Four independent test suites** — .NET, Vitest, pytest, CTest.
- **Docker Compose environment** — four services with health-gated
  dependencies and persistent volumes.

## Testing

```bash
dotnet test backend/PersonalQuant.slnx
```

```bash
npm ci --prefix frontend && npm run lint --prefix frontend && npm test --prefix frontend
```

```bash
cd quant && pytest && ruff check . && mypy
```

```bash
cd cpp-engine && cmake --preset ci && cmake --build --preset ci && ctest --preset ci
```

719 unit tests and 123 integration tests. The unit tests need nothing but the
SDK; the rest need a Docker daemon.

The backend integration tests start real PostgreSQL and Redis containers via
Testcontainers. Without Docker they **skip with an explicit reason** rather
than passing quietly. CI runners have a daemon, so all 123 of them execute
there — a green build means the search ranking, the partial unique index, the
point-in-time observation window and the migration were exercised against a
real PostgreSQL 17, not a substitute.

Those 123 share one database and nothing resets it between tests, so each one
isolates itself by using data no other test claims — its own exchange code,
ticker and identifier. A test that reuses one collides on a unique index and
fails in its setup.

## Security

Phase 0 establishes hygiene, not a security model.

- No secret is committed. `.env` is git-ignored; `.env.example` holds empty
  placeholders.
- Credentials come from the environment. No committed file contains a password.
- Connection strings are built with `NpgsqlConnectionStringBuilder` — no value
  is ever concatenated into one.
- CORS is restricted to configured origins. An unset value permits no browser
  origin, never all of them.
- Configuration is validated at start-up, so a misconfigured deployment fails
  fast instead of serving requests.
- Health endpoints log failures in full and disclose nothing to the caller.
- CI fails the build on a dependency with a known advisory, and scans history
  for secrets.
- `LIVE_TRADING_ENABLED` defaults to `false` and stays false until Phase 15.

**There is no authentication yet.** There is nothing to protect, and guessing
the model now would be rework. It arrives in Phase 19, or sooner if any part of
this leaves localhost.

## Data policy

Market data is licensed, not owned. This repository's licence covers its source
code and says nothing about data the software may one day retrieve.

No vendor data, no dataset, and no provider key exists in this repository. Any
future provider must be evaluated against the checklist in
[docs/architecture/data-policy.md](docs/architecture/data-policy.md) — API
terms, redistribution rights, storage rights, and commercial-use rights — before
integration.

## Roadmap

Twenty-one phases, numbered 0–20. **Phase numbering is canonical and frozen** —
no phase is ever renumbered, inserted or merged. Phases 0 through 5 are
complete, the Research Foundation Upgrade is complete, and everything else is
planned.

| Stage | Becomes | Phases | Status |
| --- | --- | --- | --- |
| 1 | Data foundation | 0–4 | COMPLETE * |
| — | **Research foundation** | **U1–U10** | **COMPLETE** |
| 2 | Quant platform | 5–12 | IN PROGRESS — Phases 5–7 complete |
| 3 | Trading system | 13–16 | PLANNED |
| 4 | Engineered system | 17–20 | PLANNED |

Five phases carry the dependency chain everything else inherits, and none may
be done superficially: **2** (market data ingestion) → **3** (data quality) →
**4** (corporate actions) → **8** (backtesting) → **9** (risk).

> Data correct → research trustworthy → backtest trustworthy → risk
> trustworthy → execution trustworthy.
>
> Data wrong → all of it wrong, quietly.

**Phase 1 — Instrument Master** is complete. Searching `FPT` resolves to
exactly one security, that security is classified into a sector, and every
provider's spelling of it — `FPT.HM` from one vendor, `FPT:VN` from another —
maps to the same canonical ID. Importing the same symbol list twice creates
nothing the second time.

**Phase 2 — Market Data Ingestion** is complete. Bars are stored against the
canonical identifier, deduplicated by the schema rather than by convention, and
every ingestion attempt leaves a record explaining what it did — which is what
makes a gap in a series answerable instead of merely visible. What it does not
have is a scheduler; runs are driven by the host until there is authentication
to put in front of a trigger.

**Phase 3 — Data Normalization & Quality** is complete. A discontinuity larger
than the venue permits, a session the calendar expected and did not get, and a
bar on a day the market was shut are each recorded as a finding that stays open
until something explains it. Nothing is corrected automatically. The honest
caveat is the calendar — it has to be imported, because Vietnam's cannot be
derived, and until one is, completeness is reported as unmeasured rather than
guessed.

**Phase 4 — Corporate Actions & Adjusted Data** is complete, which closes the
data foundation. A split no longer reads as a 50% crash: the series is returned
adjusted by default, the raw bars are untouched, and the adjustment is a stored
factor that can be corrected when a ratio is restated. An action landing on an
open price-limit finding closes it, so the queue Phase 3 left behind is drained
by the phase that can actually answer it. The caveat here is the mirror of the
calendar's: nothing cross-checks an imported ratio against the price series, so
a ratio transcribed as 20 instead of 2 produces a plausible factor and a ruined
chart.

## Long-term advanced research

Placed, not designed. Each has exactly one canonical owner, and none is built
during the Research Foundation Upgrade — the Upgrade only establishes their
prerequisites.

| Capability | Owner | Status |
| --- | --- | --- |
| Prediction Market Mispricing | Phase 12 | `RESEARCH ONLY` — no legal, liquid Vietnamese market exists |
| Information Diffusion | Phase 12 | `PLANNED` — unblocked by U1's announcement time |
| Implied Risk-Neutral Distribution (Breeden–Litzenberger) | Phase 12 | `BLOCKED` — Vietnam has no listed equity options |
| Backtest Overfitting Detection — core | Phase 8 | `BUILT` — DSR and PBO jobs merged; the real-data report is next |
| Advanced multiple-testing (Reality Check, SPA) | Phase 12 | `PLANNED` |

Rationale in [docs/architecture/advanced-research.md](docs/architecture/advanced-research.md).

## How to read status labels

| Label | Means |
| --- | --- |
| `COMPLETE` | Implemented, tested, and in the repository |
| `IN PROGRESS` | Being built now |
| `PLANNED` | Decided and scheduled; no code |
| `BLOCKED` | Cannot proceed — a prerequisite outside the project is missing |
| `DEFERRED` | Deliberately postponed; the trigger to revisit is recorded |
| `RESEARCH ONLY` | Explored in research; never in the production runtime |

Architecture documents additionally mark sections **DESIGNED** where a design
exists but no code does. These six are the only status values any PQT document
uses.

Full detail in [docs/roadmap/pqt-roadmap-v2.md](docs/roadmap/pqt-roadmap-v2.md).

## Design constraints decided up front

Recorded now because they are expensive to retrofit:

- **Canonical instrument identity.** Provider symbols are aliases, never keys.
  In Vietnam this is forced rather than merely wise — tickers change on
  exchange transfer and are reassigned after delisting.
- **Point-in-time correctness.** Event time, effective time, announcement time,
  observation time and revision are five distinct things and are never
  collapsed. *Implemented for prices* — `quant.bars` holds the current best
  value, `quant.bar_revisions` holds the observation history, and a `knownAsOf`
  read answers what this system believed at an instant. Announcement time
  remains recorded and unused, so adjustment still looks ahead until U4. See
  [ADR-018](docs/architecture/decisions/ADR-018-point-in-time-market-bars.md)
  and [data-architecture.md](docs/architecture/data-architecture.md).
- **No survivorship bias.** Historical universes must reflect what actually
  existed then. *Implemented, and unpopulated* — membership is append-only over
  a half-open interval, re-entry is a second spell rather than an edit, and a
  universe records the span it claims to know so that an unsourced date reads
  as unknown instead of as an empty index. No real index history is recorded
  yet, and the gap is a finding rather than a silence. See
  [ADR-020](docs/architecture/decisions/ADR-020-universe-membership-and-coverage.md).
- **Data quality is a pipeline stage**, not an assumption. Thresholds are
  per-exchange, matching the ±7% / ±10% / ±15% daily price limits.
- **Raw data is never overwritten.** Corporate actions are applied as a
  versioned adjustment layer over retained raw prices.
- **Deterministic execution path.** `strategy → signal → portfolio → risk → OMS
  → execution → broker`. A strategy has no route to a broker; the risk engine
  can reject.
- **AI advises, never trades.** The Phase 18 analyst has no path to the OMS.
  It reaches data through a registry of declared tools, never arbitrary queries.
- **External data ecosystems are optional and out-of-process.** Vietnamese data
  is PQT's own; anything else is reached, if ever, through a collector the
  operator runs outside the system, and never becomes canonical without passing
  the same normalisation, validation and provenance stages. See
  [ADR-019](docs/architecture/decisions/ADR-019-openbb-boundary.md).

## Documentation

| Document                                                                       | Contents                        |
| ------------------------------------------------------------------------------ | ------------------------------- |
| [Roadmap v2.0](docs/roadmap/pqt-roadmap-v2.md)                                 | **Canonical** — phases 0–20, U1–U10, gates, statuses |
| [Architecture overview](docs/architecture/overview.md)                         | Current and target architecture |
| [Data architecture](docs/architecture/data-architecture.md)                    | Temporal model, universes, adjustment, dataset contract, storage |
| [Quant research architecture](docs/architecture/quant-research-architecture.md) | Research protocols, Python/.NET boundary, experiments |
| [Qlib integration](docs/architecture/qlib-integration.md)                      | Adapter boundary and removal procedure |
| [OpenBB evaluation](docs/architecture/openbb-evaluation.md)                    | What OpenBB is, what PQT takes from it, source tiers |
| [Advanced research](docs/architecture/advanced-research.md)                    | The five long-term research capabilities |
| [System context](docs/architecture/system-context.md)                          | Actors and external systems     |
| [Data policy](docs/architecture/data-policy.md)                                | Market data licensing, source tiers |
| [Instrument search](docs/architecture/instrument-search.md)                    | Search, resolution, current security |
| [ADRs](docs/architecture/decisions/)                                           | Twenty-one recorded decisions   |
| [Local setup](docs/development/local-setup.md)                                 | Build, run, test, troubleshoot  |
| [Operator CLI](docs/development/operator-cli.md)                              | Provider, ingest and quality commands; exit codes |
| [Database backup](docs/development/database-backup.md)                         | Backup and restore drill, before real data |
| [Git workflow](docs/development/git-workflow.md)                               | Branching and commit standards  |

## License

**Proprietary — all rights reserved.** This repository is public to be read,
but it is **not** an open-source project and no rights are granted to reuse
the code. See [LICENSE.md](LICENSE.md).

Third-party dependencies remain under their own licences. Market data is
governed by provider terms, not by this licence.

Nothing produced by this software is financial advice.
