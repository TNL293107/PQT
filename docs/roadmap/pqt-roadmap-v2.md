# PQT Roadmap v2.0

**This is the canonical roadmap.** It supersedes the phase list previously held
in [`phases.md`](phases.md), which is now a pointer to this document. There is
one roadmap; where any other document disagrees with this one, this one is
correct and the other is a defect.

---

## Canonical project state

```
==================================================
PQT CANONICAL PROJECT STATE
==================================================
PHASE 0 — Foundation & Architecture          COMPLETE
PHASE 1 — Instrument Master                  COMPLETE
PHASE 2 — Market Data Ingestion              COMPLETE *
PHASE 3 — Data Normalization & Quality       COMPLETE *
PHASE 4 — Corporate Actions & Adjusted Data  COMPLETE *

* COMPLETE — implemented and tested, but empirically
  unvalidated against real Vietnamese market data
  until U3 is completed.
--------------------------------------------------
RESEARCH FOUNDATION UPGRADE      STATUS: COMPLETE
Gate A (U1–U5 + real-data validation) passed 2026-10-11.
Gate B (U6–U10) passed 2026-10-11.
--------------------------------------------------
PHASE 5 — Market Intelligence    STATUS: COMPLETE (2026-10-13)
PHASE 6 — Fundamentals           STATUS: COMPLETE (2026-10-22)
PHASE 7 — Factor Research        STATUS: COMPLETE (2026-12-08)
PHASE 8 — Backtest + Validation  STATUS: IN PROGRESS (sprints 12–13)
PHASE 9+                         STATUS: PLANNED
--------------------------------------------------
ADVANCED QUANT RESEARCH
 1. Prediction Market Mispricing   RESEARCH ONLY  (Phase 12)
 2. Information Diffusion          PLANNED        (Phase 12)
 3. Implied Risk-Neutral Distrib.  BLOCKED        (Phase 12)
 4. Backtest Overfitting — core    BUILT          (Phase 8)
    Advanced multiple-testing      PLANNED        (Phase 12)
--------------------------------------------------
Qlib:          RESEARCH-ONLY / OPTIONAL / ADAPTER
Real VN data:  MANDATORY FOR FOUNDATION VALIDATION
PQT:           AUTHORITATIVE DOMAIN + DATA + RESEARCH CONTRACTS
==================================================
```

### The distinction the asterisk carries

```
Implemented + tested   ≠   Empirically validated with real market data
```

Phases 2–4 are built, tested and reviewed. They have never processed a real
Vietnamese price. The only market data in this repository is a six-session
synthetic series for `DEMO`, a ticker listed on no venue, written so the
pipelines can be demonstrated on a fresh clone. That makes every correctness
property those phases claim **designed and unit-tested but not empirically
falsified**, and U3 exists to close exactly that gap.

Phases 2–4 are **not** downgraded to `PLANNED` for this reason. The code is
written and the tests pass. What is missing is evidence from reality, and
saying so precisely is more useful than moving a status label.

---

## Canonical terminology

Every PQT document uses these terms and no synonyms.

| Term | Meaning |
| --- | --- |
| **Phase N** | A numbered phase, 0–20. Numbering is canonical and frozen |
| **Research Foundation Upgrade** | The U1–U10 layer between Phase 4 and Phase 5. Not a phase; it has no number |
| **Workstream U1…U10** | Upgrade workstreams. Numbering is identity, not execution order |
| **Gate A** — *Research Data Foundation* | U1–U5 plus real-data validation. Passing it permits Phase 5 to begin |
| **Gate B** — *Complete Research Foundation* | U6–U10. Passing it permits the Upgrade to be declared `COMPLETE` |
| **Event time** | When the observed period occurred — `bars.opened_at_utc` |
| **Effective time** | When a fact became true in the world — `corporate_actions.ex_date` |
| **Announcement time** | When a fact became public — `corporate_actions.announced_on` |
| **Observation time** | When PQT learned it — `bar_revisions.observed_from_utc` / `observed_to_utc` |
| **Revision** | The ordinal identity of one statement of a fact — `bars.revision`, `corporate_actions.version`. **Not a time** |
| **`knownAsOf`** | The query parameter selecting an observation-time cut |
| **Canonical dataset** | The PQT-owned research dataset defined by U5, identified by `dataset_version` + `schema_version` + manifest `sha256` |
| **Strict / permissive** | The two null-announcement policy modes (U4) |
| **Storage tiers** | *system of record* · *raw store* · *research store* · *analytical store* · *cache* |

### Status values

Only these six. No document may invent another.

`COMPLETE` · `IN PROGRESS` · `PLANNED` · `BLOCKED` · `DEFERRED` · `RESEARCH ONLY`

### Phase numbering is canonical and frozen

> **Phases are numbered 0–20. This numbering is canonical. No future agent may
> renumber, insert, merge, or invent phases, and no alternative numbering may be
> introduced.**

Capabilities may be reassigned between phases by an explicit, documented
decision. The numbers themselves do not move. A phase number in a commit
message, an ADR or a code comment must mean the same thing in five years as it
does today, and the previous roadmap's numbering drift is the reason this rule
is written down.

### ADR-001 through ADR-014 use pre-rebaseline numbering

Those records were written before this rebaseline and **have deliberately not
been edited**, under the convention stated in
[`../architecture/decisions/README.md`](../architecture/decisions/README.md):
*an ADR is not updated when a decision changes; a new ADR supersedes it, so the
reasoning at the time is preserved.*

A phase number inside ADR-001…014 therefore refers to the **old** roadmap. The
mapping is:

| Old | New | Phase |
| --- | --- | --- |
| 7 | 11 | News, Events & Alternative Data |
| 8 | 7 | Factor Research & Feature Platform |
| 9 | 8 | Backtesting & Research Validation |
| 10 | 9 | Risk Engine |
| 11 | 10 | Portfolio Management |
| 12 | 13 | Paper Trading |
| 13 | 14 | Order Management System |
| 14 | 15 | Broker Integration |
| 15 | 16 | Reconciliation |
| 16 | 17 | C++ Performance Engine |
| 17 | 18 | AI Research Analyst |
| 18 | 19 | Production Hardening |
| 19 | 20 | Public Demonstration |

Phases 0–6 are unchanged. ADRs from **015 onward** use this roadmap's
numbering. Living architecture documents outside `decisions/` are kept current
and use the new numbering throughout.

---

## Phase table

| # | Phase | Owns | Status |
| --- | --- | --- | --- |
| 0 | Foundation & Architecture | Layering, DI, configuration, health, Docker, CI, four toolchains | COMPLETE |
| 1 | Instrument Master | Canonical identity, listing lifecycle, sector taxonomy, identifier aliases, search | COMPLETE |
| 2 | Market Data Ingestion | Fetch, normalise, deduplicate, provenance, resume checkpoints, audit | COMPLETE * |
| 3 | Data Normalization & Quality | Trading calendar, price bands, gaps, staleness, recorded findings | COMPLETE * |
| 4 | Corporate Actions & Adjusted Data | Eight action types, adjustment factors, adjustment-on-read | COMPLETE * |
| — | **Research Foundation Upgrade** | **U1–U10; Gates A and B passed 2026-10-11** | **COMPLETE** |
| 5 | Market Intelligence Terminal | Command bar, charts, watchlist, market breadth, workspace, dataset & coverage registry — scope and slices in [ADR-026](../architecture/decisions/ADR-026-market-intelligence-terminal.md) | COMPLETE |
| 6 | Fundamental & Financial Data | Statements, ratios, point-in-time fundamentals with `reported_at` — source in [ADR-029](../architecture/decisions/ADR-029-fundamentals-source.md); declared complete by the operator 2026-10-22 at the end of sprint 8 ([definition of done](phase-6-definition-of-done.md)) | COMPLETE |
| 7 | Factor Research & Feature Platform | Features, factors, signals, probability calibration and expected-value substrate, declarative labelled-dataset specification; declared complete by the operator 2026-12-08 at the sprint 11.6 close ([definition of done](phase-7-definition-of-done.md)) | COMPLETE |
| 8 | Backtesting & Research Validation | Event-driven backtest under Vietnamese market rules, **plus research validation: walk-forward, out-of-sample, perturbation, Deflated Sharpe Ratio, PBO** — opened 2026-12-08, sprints 12–13 ([plan](sprint-12-13-plan.md)) | IN PROGRESS |
| 9 | Risk Engine | Ex-ante exposure, ex-post attribution, scenarios | PLANNED |
| 10 | Portfolio Management | Construction, optimisation, rebalancing | PLANNED |
| 11 | News, Events & Alternative Data | Corpus, entity mapping, event classification, sentiment | PLANNED |
| 12 | Advanced Quant Research | Information diffusion · advanced multiple-testing · implied risk-neutral distribution · prediction-market mispricing | PLANNED |
| 13 | Paper Trading | Simulated execution against live prices | PLANNED |
| 14 | Order Management System | Order lifecycle, state machine, audit trail | PLANNED |
| 15 | Broker Integration | Broker adapters, credentials, safety gates | PLANNED |
| 16 | Reconciliation | Positions, cash and fills against broker truth | PLANNED |
| 17 | C++ Performance Engine | Backtest inner loop, order book — **only after measurement**, per [ADR-005](../architecture/decisions/ADR-005-cpp-performance-layer.md) | PLANNED |
| 18 | AI Research Analyst | Research assistance and cited analysis, MCP server, quant tool registry; **never an order path** | PLANNED |
| 19 | Production Hardening | Authentication, multi-user, secrets, observability, deployment | PLANNED |
| 20 | Public Demonstration | Portfolio presentation | PLANNED |

`LIVE_TRADING_ENABLED` defaults to `false` and stays false until Phase 15.

### Why this ordering differs from the previous roadmap

News and alternative data moved later, and factor research and backtesting
moved earlier. The reason is dependency, not preference: news is the most
expensive data phase — Vietnamese-language NLP is a project in itself — and
**nothing downstream depends on it** until information diffusion in Phase 12.
Factor research depends only on prices and fundamentals, both of which exist by
Phase 6. Making the quant chain wait behind a corpus it does not need would
delay the phases that everything else in the system inherits from.

Research validation moved *into* Phase 8 rather than sitting in an
advanced-methods bucket, because a backtest without an overfitting check is not
a finished backtest.

---

## Research Foundation Upgrade

The Upgrade sits between Phase 4 and Phase 5. It exists for two reasons: to
make the Phase 0–4 data architecture **empirically valid** against real
Vietnamese market data, and to establish the research foundation that Phases
7–12 will depend on.

It is not a phase and has no number. It is a layer.

### The gate model

```
Phase 4 COMPLETE
      ↓
U1 → U2 → U3 → U4 → U5
      ↓
  ══════════════════════════════════════
   GATE A — RESEARCH DATA FOUNDATION
   U1–U5 + real-data validation
  ══════════════════════════════════════
      ↓
   ┌──────────┴──────────┐
   ↓                     ↓
Phase 5              U6 → U7 → U10 → U9 → U8
Market Intelligence        ↓
                    ══════════════════════════
                     GATE B — COMPLETE
                     RESEARCH FOUNDATION
                    ══════════════════════════
                           ↓
              Upgrade may be declared COMPLETE
```

**Phase 5 is gated by Gate A only.** Qlib, experiment tracking and the complete
Python research infrastructure do not block the Market Intelligence Terminal:
the terminal consumes data, not experiments, and holding a UI phase behind a
research adapter would be gating on the wrong thing.

**Gate B is required before the Upgrade may be called `COMPLETE`.** Until then
its status is `IN PROGRESS`, even if Phase 5 is under way.

Numbering is identity, not order. Execution order within each gate:

- **Gate A** — `U1 → U2 → U4` in sequence, with `U3` running alongside once U2 lands, then `U5`
- **Gate B** — `U6 → U7`, then `U10 → U9 → U8`

### The one cross-gate dependency

**Phase 8 cannot complete before Gate B, because it depends on U9's
`trial_count`.** The Deflated Sharpe Ratio and the Probability of Backtest
Overfitting both require the number of configurations that were tried, and only
a complete experiment log records that. Phases 5, 6 and 7 need Gate A alone;
Phase 8 needs both gates.

---

### U1 — Temporal / Point-in-Time Correctness · Gate A ✅

**Objective.** Make "what did PQT believe at instant *T*" answerable in SQL,
without regressing any Phase 2–4 behaviour.

Five temporal concepts, never collapsed:

| # | Concept | Field | Collapsing it causes |
| --- | --- | --- | --- |
| 1 | Event time | `bars.opened_at_utc` — exists | — |
| 2 | Effective time | `corporate_actions.ex_date` — exists | Adjusting the wrong bars |
| 3 | Announcement time | `corporate_actions.announced_on` — exists, **unused** | **Look-ahead** — acting on news before it existed |
| 4 | Observation time | absent → new `bar_revisions.observed_from_utc` / `observed_to_utc` | **Revision leak** — restated history treated as originally known |
| 5 | Revision | `bars.revision`, `corporate_actions.version` — exist | Loss of *which statement* a value came from |

**Revision is not observation time and must never be used as one.** A revision
number is the ordinal identity of a statement; it carries no clock and cannot
answer "what did we know at *T*". Both are stored, both are required, and
neither substitutes for the other.

**Acceptance criterion.**

> A point-in-time query must never return information whose observation time is
> later than the requested `knownAsOf`.

Design, the T0–T3 scenario and the required tests are in
[`../architecture/data-architecture.md`](../architecture/data-architecture.md).

**Where it stands.** The price half is implemented: `quant.bar_revisions`, the
append-only observation history, and the `knownAsOf` read over it, per
[`../architecture/decisions/ADR-018-point-in-time-market-bars.md`](../architecture/decisions/ADR-018-point-in-time-market-bars.md).
Concept 3 is read since U4: the cumulative factor is taken over actions with
`announced_on <= knownAsOf`, so an adjusted as-of read is point-in-time in both
halves — per
[`../architecture/decisions/ADR-022-announcement-aware-adjustment.md`](../architecture/decisions/ADR-022-announcement-aware-adjustment.md).

---

### U2 — Universe & Survivorship Correctness · Gate A ✅

**Objective.** Make historical constituent sets a recorded fact, and let the
ingestion universe be driven by them.

The bias being eliminated:

```
today's VN30  →  backtest in 2018                              ✗ survivorship
backtest date →  historical universe → only what belonged then  ✓
```

Must support historical index membership, entry date, removal date, delisted
securities, suspended securities, historical constituent sets, and point-in-time
universe queries. The instrument master already never deletes, which solves
half the problem; recorded membership solves the other half.

**Where the honesty lives.** Historical VN30 and VNINDEX membership is
genuinely hard to source. The model is built now and populated with whatever is
obtainable; **coverage gaps are recorded as data-quality findings rather than
left to look like completeness.** An empty membership history and a complete
one must never be indistinguishable.

**Where it stands.** The model is implemented: half-open append-only
membership, an as-of read, a gist exclusion constraint refusing overlap while
permitting re-entry, a coverage claim stored on the universe, and coverage
findings raised by the import in its own transaction. Design and rejected
alternatives are in
[`../architecture/decisions/ADR-020-universe-membership-and-coverage.md`](../architecture/decisions/ADR-020-universe-membership-and-coverage.md).

**VN30 now has a real membership history, and it is short on purpose.** It
was transcribed from HOSE's constituent tables for five semi-annual reviews,
July 2024 to July 2026, plus the extraordinary DGC→BSR swap of 13 May 2026. It
declares coverage from **5 August 2024 up to 18 September 2026** and claims
nothing outside that span: an as-of read for 2023 still answers *unknown*.
Earlier years need earlier review notices transcribed; today's set must not
stand in for them. What was sourced primary and what secondary is recorded in
[`../../data/fixtures/README.md`](../../data/fixtures/README.md).

The first universe-driven backfill (`pqt ingest backfill --universe VN30`, raw
CafeF) and the first non-DEMO export (`pqt dataset export --universe VN30`, then
`verify`) have both run over that span. Doing so surfaced a stale venue (BSR,
moved from UPCOM to HOSE; now `pqt instrument transfer`) and a seeder that
re-created a moved security on every start-up.

**U3 does not wait for this.** Ingesting one real ticker needs no membership
history. Driving the ingestion policy from a universe becomes possible once one
is populated; it is an option, not a prerequisite.

---

### U3 — Real Vietnamese Data Provider Integration · Gate A · **MANDATORY** ✅

> **U3 is mandatory. It must not be downgraded, deferred, or satisfied by
> fixtures.** Synthetic data does not satisfy Gate A. No claim about Phase 2–4
> correctness may be made until U3 passes.

**Enforced layering.**

```
External provider
      ↓
Provider adapter / collector    ← provider names, units and symbology stop HERE
      ↓
Canonical PQT market data schema
      ↓
PIT · data quality · corporate actions
      ↓
Canonical research dataset
```

No provider-specific schema, field name, identifier or semantic may appear in
`PersonalQuant.Domain` or `PersonalQuant.Application`. The existing
`IMarketDataProvider` port already enforces this and U3 must not weaken it. PQT
must be able to switch providers without touching the domain model or the
research contracts.

`FileMarketDataProvider` **remains permanently available** as the deterministic
fallback and test provider. It is not scaffolding awaiting removal.

Provider evaluation — the capability matrix, the seven questions that must be
kept separate, and the licensing position — is recorded in
[ADR-015](../architecture/decisions/ADR-015-vietnam-market-data-provider.md).

**Also in scope**, because real data makes them prerequisites rather than
improvements: a bulk-load path for backfill, a real Vietnamese trading calendar
including Tet with calendar import enabled, and telemetry on the ingestion path.

**Provider plurality, once there is more than one.** U3 is the first point at
which the registry holds a second provider, and three things break at exactly
that moment. They are named here rather than discovered later, and each is
small:

| Gap today | What U3 adds |
| --- | --- |
| A provider declares only `Code` and `SupportedIntervals` | Declared capability and coverage metadata — which instruments, which range, which datasets — so an unsupported request is skipped with a reason rather than failing after three retries |
| `TryResolveDefault` fails outright once two providers are registered | Explicit provider selection on the request. Ambiguity is resolved by the caller, never by registration order |
| Nothing notices a series assembled from two providers | A mixed-source series raises a Phase 3 data-quality finding, reusing the existing findings machinery |
| Ingestion and backfill are host-driven with no operator surface | An operator CLI over the existing application layer — the surface the bulk-load path above already needs |

**Where U3 stands.** Everything above is implemented except the evidence.
`ProviderCapability` is declared per source and selection is explicit, with
automatic fallback rejected and a test proving a failing source is never
followed by a second. The Vietcap adapter is native, parses decimals without
passing through `double`, and produced 1,164 real daily FPT bars — the first
real Vietnamese prices through the Phase 2–4 pipeline, on which point-in-time
reads are now demonstrated against real data rather than a fixture. The real
exchange calendar is transcribed for 2022–2026 from the annual holiday notices.
Mixing a raw series with a source-adjusted one is refused at ingest as well as
on read, and an operator CLI now triggers ingestion, backfill and finding
resolution as instructions rather than as configuration plus a restart —
[`../development/operator-cli.md`](../development/operator-cli.md).

**What U3 has not done is the part Gate A actually asks for**, though it is no
longer blocked. The criterion is one known bonus, rights issue or split
reproduced through the corporate action engine, and the source that was ingested
serves prices **already adjusted** — leaving no discontinuity for the engine to
explain. That was recorded as unreachable from free sources; it is not. CafeF
serves raw closes back to listing, its date parameters work in `MM/dd/yyyy` and
are ignored in silence in any other format, and `FPT` on 27 May 2016 carries a
−13.68% gap in the raw series against +1.41% in the adjusted one — a move the
±7% band makes impossible, which is exactly the entitlement the engine has to
account for. See
[ADR-021](../architecture/decisions/ADR-021-raw-vietnamese-price-history.md).

**That criterion has since been met, on 16 September 2026.** The adapter exists
(`CafefMarketDataProvider`, raw, registered), the action is recorded, and the
series has been run through the engine:

- 61 raw daily `FPT` bars were ingested from CafeF for Q2 2016, and the quality
  inspector raised a `PriceLimitBreach` from them — `-13.68 % from 47500.0`,
  against HOSE's ±7% band.
- Two entitlements went ex on 27 May 2016 and both are recorded in
  `data/fixtures/corporate-actions.csv`: the remaining FY2015 cash dividend of
  1,000₫ per share, and the FY2015 stock dividend of 20:3. Their factors are
  `0.9789473684` and `0.8695652174`, whose product is `0.8512585812`.
- `47,500 × 0.8512585812 = 40,434.78` against a printed close of `41,000`, a
  move of +1.40% — an ordinary session. The breach is explained, and
  `ActionWithoutDiscontinuity` is not raised.
- Read back adjusted, the step across the ex-date is `1.01398` against CafeF's
  own adjusted series at `1.01412`: a residual of `-0.0137%`, smaller than the
  ±0.09% rounding noise CafeF's two-decimal adjusted quotes carry on ordinary
  days.

Reproducing it surfaced one product bug, now fixed: the discontinuity check read
**one action at a time**, so the cash dividend alone implied a close of 46,500
against the 41,000 that printed and a correctly transcribed entitlement was
reported as a transcription error. Actions sharing an ex-date are now judged by
the product of their factors, which is what the series is read through.

The U2 membership and the export over a real universe have since been done too;
see U2. The VN30 backfill raised five more price-limit breaches from real bars.
Each was a sourced entitlement, and one of them (MBB, a rights issue beside a
stock dividend) exposed a second composition bug, which adjustment rules version
2 fixes.

**Automatic provider fallback is rejected, not merely unimplemented.** Falling
through to a second provider when the first is unavailable would silently
assemble one series from two symbologies, two adjustment conventions and two
revision policies, and a backtest would inherit the mixture without knowing.
PQT records `source` per bar and makes the mixture *visible*; it does not create
it. This is a deliberate divergence from how OpenBB's provider selection
behaves, and the reasoning is in
[`../architecture/openbb-evaluation.md`](../architecture/openbb-evaluation.md).

Keep this note tight. U3 gates Phase 5 and must not swell.

---

### U4 — Adjustment & Announcement Awareness · Gate A ✅

**Objective.** Close look-ahead in the adjustment path, and catch action data
that was transcribed wrongly.

**Where it stands.** Implemented. The decision, the alternatives and what it
costs are in
[`../architecture/decisions/ADR-022-announcement-aware-adjustment.md`](../architecture/decisions/ADR-022-announcement-aware-adjustment.md).
`price_adjustments` carries `announced_on`; `BarQuery` carries the policy; the
bars endpoint takes `announcementPolicy` and reports the policy, the instant,
and how many factors were applied and withheld; the console's `GP` takes
`--strict`. An action whose factor no discontinuity supports raises
`ActionWithoutDiscontinuity`.

The Phase 4 shape is correct and does not change:

```
raw data + corporate action events + versioned adjustment rules  →  adjusted view (on read)
```

What changes is the read. The cumulative factor product is taken over the
actions with `announced_on <= knownAsOf`, and the null-announcement policy is
explicit rather than implied:

| Mode | Null `announced_on` | Default for |
| --- | --- | --- |
| **Strict** | Excluded | Backtests, dataset export |
| **Permissive** | Included | Charting, terminal display |

Every response states which mode and which `knownAsOf` produced it. "We do not
know when this was announced" must never silently become "we always knew".

U4 also closes the gap Phase 4 recorded against itself: an action whose implied
factor does not correspond to an observed discontinuity raises a data-quality
finding, reusing Phase 3's machinery rather than inventing a mechanism.

---

### U5 — Canonical Dataset Contract · Gate A ✅

**Objective.** Define the research dataset PQT owns, so that no third-party
research framework can become the canonical data model.

**Where it stands.** Implemented, per
[`../architecture/decisions/ADR-023-canonical-dataset-contract.md`](../architecture/decisions/ADR-023-canonical-dataset-contract.md).
`pqt dataset export` writes Parquet and a manifest governed by a published JSON
Schema; `pqt dataset verify` recomputes every file digest and the manifest's own
content hash. The export refuses when a universe's membership is unknown, and
defaults to the strict announcement reading.

The manifest carries instrument identity, timestamps, OHLCV, corporate actions,
adjustment state, provider lineage, revision and version, PIT semantics,
`dataset_version` and `schema_version`. Full field list in
[`../architecture/data-architecture.md`](../architecture/data-architecture.md).

**Boundary against U7.** U5 defines the contract and writes Parquet to a
configured directory, which needs no new infrastructure. U7 decides the broader
storage architecture. The two gates do not collide.

---

### U6 — Quant Research Abstraction Layer · Gate B ✅

**Objective.** PQT-owned, framework-agnostic research contracts. **PQT owns the
abstractions; third-party engines implement adapters against them.** Qlib's
architecture is studied, not copied.

Protocols: `DataProvider` · `Dataset` · `FeatureEngine` · `FactorEngine` ·
`Model` · `SignalEngine` · `Strategy` · `PortfolioConstructor` · `Backtester` ·
`RiskEngine` · `ResearchValidator` · `ExperimentTracker`.

Every protocol that touches data declares a lookback and an as-of. A feature
that cannot state how far back it reads cannot be validated against a
point-in-time dataset, and that is what makes look-ahead *detectable* rather
than merely discouraged.

The deliverable that proves the layer is one complete vertical slice — dataset
to factor to rank to portfolio to return series to IC/IR. A framework with no
strategy through it is untested scaffolding.

Detail in
[`../architecture/quant-research-architecture.md`](../architecture/quant-research-architecture.md).

**Complete, 11 October 2026.** The twelve protocols are declared; a dataset is
loaded only after its files and its manifest's content hash are verified (the
Python hash agrees with the .NET one on every manifest written); engines see
data only through a point-in-time harness that raises on look-ahead, on reads
deeper than the declared lookback, and on scoring a non-member, each shown
firing by a planted cheat. The slice ran over the real VN30 export: twelve
rebalances, mean IC +0.069, t +0.64 — the plumbing proven, no claim about the
factor. It exposed that a point-in-time export has no bars before a name's
admission, so new members wait a full lookback before they can be scored; the
remedy is an export warm-up window, recorded for U7/Phase 7. One dependency
was added, `pyarrow`.

---

### U7 — Research Storage · Gate B ✅

| Tier | Technology | Justification |
| --- | --- | --- |
| System of record | PostgreSQL 17, `quant` schema | Unchanged; correct |
| Raw store | PostgreSQL today, behind a payload-store seam | Object storage becomes an implementation, not a migration |
| Research store | Parquet — immutable, versioned, hashed | A dataset version becomes a file with a hash, not a database state |
| Analytical store | DuckDB, embedded ✅ | Reads Parquet natively; no server, no operations |
| Experiment store | PostgreSQL, `research` schema | Must be transactional and joinable to instruments |
| Cache | Redis | **Has its job:** a distributed lock per ingestion series, held by every pass and failing closed when Redis is down — which is what keeps it in the readiness gate. Manifest caching not done. See [ADR-003](../architecture/decisions/ADR-003-redis.md#amendment--2026-10-11-u7-redis-holds-the-ingestion-series-lock) |

**Rejected, with the trigger that would reverse it.** TimescaleDB and
ClickHouse. Daily bars for roughly 400 Vietnamese tickers across fifteen years
is about 1.5 million rows; PostgreSQL will not notice. Revisit at one-minute
bars across more than 500 instruments over more than three years — roughly 150
million rows — or when a range query on `bars` exceeds about a second.

Qlib's `.bin` format is adapter scratch space and never a PQT storage tier.

**Analytical tier implemented, 11 October 2026.**
`personal_quant.research.analytical.connect` verifies a build and opens an
in-memory DuckDB connection over it, with three views: `bars` (prices
`DECIMAL(38,10)` cast from the exporter's strings, never through `DOUBLE`;
`session` the UTC date of the bar), `membership` (the manifest's spells, or
one open spell per instrument for an as-of build) and `manifest` (one row —
dataset id, version and content hash among it — so every answer is tied to its
build). DuckDB is handed the verified bytes as Arrow, not the file's path, and
the connection cannot read a file at all, so no query sees data that was not
verified. Tests hold it to the Python loader row for row and value for value.
`duckdb` is the package's second runtime dependency.

**Gate B's criterion for U7 is met, 11 October 2026**: the analytical tier is
working and Redis has its job (the ingestion series lock). The experiment
store is U9's, and done. The raw store's payload-store seam is `DEFERRED`:
raw batches stay in PostgreSQL, where a few kilobytes per call is nothing,
and a seam with one implementation would be abstraction ahead of need.
Trigger to revisit: raw payloads past roughly 10 GB, intraday ingestion, or a
second store actually wanted (object storage for archive).

---

### U8 — Qlib Research Adapter · Gate B ✅

**Posture: research-only, optional, outside the production runtime,
replaceable.** Recorded in
[ADR-017](../architecture/decisions/ADR-017-qlib-research-adapter.md) and
detailed in
[`../architecture/qlib-integration.md`](../architecture/qlib-integration.md).

PQT remains the owner of data lineage, revisions, PIT semantics, instrument
identity, adjustment rules, canonical datasets and research contracts. Qlib is
an adapter and must be removable without redesigning PQT.

**Complete, 11 October 2026.** `personal_quant.integrations.qlib.QlibLightGBM`
satisfies PQT's `Model` with Qlib's `LGBModel`, fed rows PQT built through the
point-in-time harness; Qlib's data layer is never imported, and predictions,
training curve and `describe()` — `research_engine`, `research_engine_version`
— come back as builtins. Qlib is the `research` extra, pinned `pyqlib==0.9.7`,
which publishes wheels up to CPython 3.12 only. **Working:** with the extra
installed on 3.12 (LightGBM 4.7.0, MLflow 3.17.0) the quant suite passes —
186 tests, the adapter's nine included, with only the database and real-export
tests skipping — it learns a planted relationship,
refits to identical predictions and writes nothing outside its scratch — and a
walk-forward run over the real VN30 export (three momentum windows as
features, the 21-session forward return as label) trained on 168 rows and
predicted all six test periods: IC −0.08, t −0.74, the plumbing proven and no
claim about the model. **Provably optional:** the default suite runs without
Qlib, adapter tests skipping with the install command; in a fresh interpreter
with Qlib made unimportable every module of the package imports, and with it
installed none of them loads Qlib, MLflow or LightGBM. **Confined:** an AST
guard run in CI fails on `import qlib` or `import mlflow` anywhere outside the
adapter package, and is shown to fire on eleven planted imports. A separate,
non-required CI job installs the extra and runs the adapter. Not built:
Alpha158/Alpha360 behind `FeatureEngine`, and mapping a run into the experiment
store, which is U9's.

---

### U9 — Experiment Tracking & Reproducibility · Gate B ✅

**Objective.** *Same dataset version + same code commit + same configuration ⇒
identical result.*

Every run records its experiment, strategy, universe and universe as-of,
dataset version, schema version, feature/factor/model versions, parameters,
code commit, random seed, training/validation/test windows, transaction costs,
slippage, execution assumptions, research engine and engine version, results,
metrics, artifacts and timestamps — and **`trial_count`**.

`trial_count` is not bookkeeping. It is a statistical input: the Deflated
Sharpe Ratio and PBO both require the number of configurations tried, and only
the experiment log can supply it. Phase 8 depends on this column existing.

**Complete, 11 October 2026.** `research.experiments`, `runs`, `run_metrics`
and `run_artifacts` hold every run the worker finishes, written in the same
transaction that completes its job. A run records the dataset build it read
(never "latest"), its content hash, the factor version, the parameters and
their canonical hash, the code commit the worker image was built from, the
engine and its version, and `trial_index` / `trial_count`, assigned under a
lock on the experiment so concurrent workers cannot share one. `pqt research
reproduce <run>` re-executes a run from its record and diffs every metric
exactly; it is refused when the dataset version is gone or hashes differently,
or the factor version is not the one the code computes. Proven on the local
stack: two runs counted 1 of 1 and 2 of 2, and the first reproduced
*identical*, on the same commit. Windows (train/valid/test), costs, slippage
and seeds are columns waiting for the first strategy that has them — the
momentum slice has none.

---

### U10 — Python / .NET Research Boundary · Gate B ✅

**Objective.** Close the question [ADR-004](../architecture/decisions/ADR-004-python-quant-layer.md)
left explicitly open.

Decision: **PQT exports, Python consumes, PQT records.** Python reads
PostgreSQL and Parquet; a `research.jobs` table owned by .NET migrations is
polled by a worker container; Python writes only into the `research` schema.

Enforced by mechanism rather than convention: a research database role with
read access to `quant` and no write grant. Recorded in
[ADR-016](../architecture/decisions/ADR-016-python-dotnet-research-boundary.md).

**Complete, 11 October 2026.** The backend's migration creates the `research`
schema, `research.jobs` and the `quant_research` role; the backend gives the
role a login only when `RESEARCH_DB_PASSWORD` is set. Proven as that role
against PostgreSQL: reads of `quant` succeed, and `INSERT`, `UPDATE`,
`DELETE`, `TRUNCATE` and `CREATE` in `quant` are refused with `42501`. The
operator queues work with `pqt research submit momentum-slice`; the
`quant-worker` container (Compose profile `research`) claims it with a lease
and records the result. Run end to end on the local stack: a job over the VN30
export was claimed within a second and succeeded with the slice's figures.
Nothing depends on the worker, and a test holds the compose file to that.

---

## Dependency graph

```
Phase 0 → 1 → 2 → 3 → 4
                       ↓
        ┌──── RESEARCH FOUNDATION UPGRADE ────┐
        │  U1 PIT                             │
        │    ↓                                │
        │  U2 Universe ──→ U3 Real VN data    │
        │    ↓                                │
        │  U4 Adjustment / announcement       │
        │    ↓                                │
        │  U5 Canonical dataset contract      │
        └──────────────┬──────────────────────┘
                       ↓
                ═══ GATE A ═══
                       ↓
        ┌──────────────┴──────────────┐
        ↓                             ↓
   Phase 5                      U6 Abstraction
   Market Intelligence                ↓
        ↓                       U7 Research storage
   Phase 6 Fundamentals               ↓
        ↓                       U10 Boundary
   Phase 7 Factor Research            ↓
        ↓                       U9 Experiments
   Phase 8 Backtesting +              ↓
           Research Validation   U8 Qlib adapter
        ↓         ↘                   ↓
   Phase 9 Risk    Phase 11    ═══ GATE B ═══
        ↓          News/Events
   Phase 10 Portfolio  ↙
        ↓            ↙
   Phase 12 Advanced Quant Research
        ↓
   Phase 13 Paper Trading → 14 OMS → 15 Broker → 16 Reconciliation
        ↓
   Phase 17 C++ → 18 AI Analyst → 19 Production → 20 Demonstration
```

Phase 8 also depends on Gate B, through U9. That edge is not drawn above
because it crosses the diagram; it is stated in
[the cross-gate dependency](#the-one-cross-gate-dependency) and must not be
forgotten.

---

## Advanced quant research — ownership matrix

Every capability has **exactly one** canonical owner. No additional phases are
created for them, and no ownership is duplicated across Phases 7, 8, 11 or 12.

| Capability | Canonical owner | Status | Prerequisites |
| --- | --- | --- | --- |
| Prediction Market Mispricing | **Phase 12** | `RESEARCH ONLY` | Calibration and expected-value substrate (Phase 7); a legally usable, sufficiently liquid market |
| Information Diffusion | **Phase 12** | `PLANNED` | U1 announcement time · Phase 8 event-study framework · Phase 11 news and event corpus · entity-to-instrument mapping |
| Implied Risk-Neutral Distribution (Breeden–Litzenberger) | **Phase 12** | `BLOCKED` | Options instrument and quote/surface model; adequate options, strike and quote data |
| Backtest Overfitting Detection — **core** | **Phase 8** | `BUILT` (2026-12-14) | U1 · U2 · U9 `trial_count` · Phase 7 |
| Advanced multiple-testing (Reality Check, SPA, large-scale CSCV) | **Phase 12** | `PLANNED` | Phase 8 plus a genuine strategy library |

Rationale and prerequisites in
[`../architecture/advanced-research.md`](../architecture/advanced-research.md).

---

## Capabilities taken from the OpenBB review

OpenBB was evaluated on 2026-08-29. **No new phase and no new workstream was
created**, and Gate A is unchanged. Four architectural ideas were adopted, each
assigned to a phase or workstream that already existed; OpenBB itself is
`DEFERRED` and is not a dependency. Research record in
[`../architecture/openbb-evaluation.md`](../architecture/openbb-evaluation.md);
decision in [ADR-019](../architecture/decisions/ADR-019-openbb-boundary.md).

| Capability | Owner | Notes |
| --- | --- | --- |
| Provider capability metadata, explicit provider selection, operator CLI | **U3** | Detailed in [U3](#u3--real-vietnamese-data-provider-integration--gate-a--mandatory) above. Automatic fallback rejected |
| Dataset & coverage registry | **Phase 5** | Answers *what data does PQT hold for this instrument* |
| Declarative labelled-dataset specification | **Phase 7** | Completes U5 and U6; does not duplicate them |
| MCP server, quant tool registry, PIT-aware tool contract | **Phase 18** | AI reaches data through registered tools only |
| Read-side Python facade (`pqt` SDK) | **U6 · U10** | **Already owned.** Named here as a deliverable of the existing workstreams, not as new work |

### The rule underneath all of them

> **One application core, many interfaces. No interface holds business logic.**

REST, the Python facade, the CLI and MCP are four ways into the *same*
application layer. A capability reachable through one and not the others is a
layering defect, not a feature, and the existing inward-pointing dependency rule
([ADR-001](../architecture/decisions/ADR-001-modular-monolith.md)) is what makes
this enforceable rather than aspirational.

### Phase 5 — dataset & coverage registry

Answers, for any instrument, which datasets PQT holds and to what extent:

```
FPT
  Historical price       ✓  2015-01-02 → 2026-08-28   provider VNX   1 finding open
  Corporate actions      ✓  2015-01-02 → 2026-08-28
  Universe membership    ✓  VN30 from 2018-03-01
  Fundamentals           ✗  Phase 6
  Intraday               △  1d only
```

**Boundary, stated so the scope cannot drift.** The registry is *read-only
coverage introspection* over facts the data phases already record. It is **not**
a provider-management system: it does not configure, enable, credential,
schedule or health-manage providers, and it owns no state of its own.

It also carries the honesty rule U2 established — an absent dataset and an
unmeasured one must never render identically.

**Built, 11 October 2026**, as `GET /instruments/{id}/coverage`, `pqt coverage`
and the console's `COV`, with four states — held, not held, not measured, not
collected — decided in one application query
([ADR-026](../architecture/decisions/ADR-026-market-intelligence-terminal.md)).

### Phase 5 — where it stands

Every capability the phase names has a first slice, each reachable from the
API, the CLI and the console alike: the console and its command language, the
`GP` candlestick chart, the coverage registry, market breadth over a universe's
point-in-time members (`breadth VN30`), watchlists and saved workspaces. The
last two are the API's first writes, behind an operator key until Phase 19
([ADR-027](../architecture/decisions/ADR-027-operator-write-path.md)).

**Phase 5 is `COMPLETE`, declared by the operator on 13 October 2026** on the
evidence below. Sprint 4 built
what the definition of done below asks for and exercised it on the live stack
on 13 October 2026, after re-ingesting the VN30 history on a new machine:

| # | Criterion | Evidence |
| --- | --- | --- |
| 1 | One application core | Quotes, venue breadth and watchlist quotes are application queries behind `GET /watchlists/{name}/quotes`, `GET /venues/{code}/breadth`, `pqt watchlist quotes`, `pqt universe breadth --venue` and the console's `wl show` / `breadth --venue` |
| 2 | One quote | An integration test asserts a watchlist's quotes equal the breadth rows field by field; live on 2026-09-17, five VN30 names were identical on all six fields |
| 3 | The exchange's reference | Live: TCX closed at 31,800 on 2026-09-17, its restated reference rounded to the tick, and is now unchanged rather than a fractional advance; HDB's 2026-10-09 reference reads 21,550, as HOSE set it |
| 4 | Venue-wide breadth | Live: HOSE on 2026-09-17, 36 equities, with how many lack a listing date (36) and which were never ingested (none) |
| 5 | Honest coverage | The venue calendar is transcribed from 2016 (63 closed sessions for 2016–2021, plus two HOSE outage days); `pqt coverage FPT` now counts missing sessions over its 2016 bars instead of answering *not measured* |
| 6 | Writes stay guarded | Sprint 4 added only reads; the write path is ADR-027's, reviewed in sprint 3 |
| 7 | Exercised live, suites green | 1,098 unit and 198 integration tests on this machine, 299 frontend; Python runs in CI only here (no interpreter on the new machine) |

The live run found one real defect, fixed in sprint 4: two share
distributions on one session compounded instead of adding (HDB, 9 October
2026; `DataRules.AdjustmentVersion` 3). The terminal's real-data reach is still
VN30 since August 2024, and there is no intraday view.

### Phase 5 — definition of done

Written at the start of sprint 4 (12 October 2026), so the sprint is measured
against it rather than the other way round. Phase 5 is `COMPLETE` when the
operator declares it on this evidence:

1. **One application core.** Every terminal function — coverage, breadth,
   quotes, the price chart's series, watchlists, workspaces — is an
   application-layer query reachable from the API, the CLI and the console,
   and none computes in a surface what the server could (ADR-026).
2. **One quote.** Breadth and a watchlist read the same quote service, and a
   name on a list shows the move breadth counts for it on the same session —
   evidenced field by field in a test and on the live stack.
3. **The exchange's reference.** A previous close restated for an action going
   ex is rounded to the venue's tick, so a close at the published reference is
   unchanged, not a fraction of a per cent either way.
4. **Venue-wide breadth.** Breadth over every instrument listed on a venue on
   the session, stating how many listed names have no data at all.
5. **Honest coverage.** The coverage registry measures missing sessions over
   every span PQT holds bars for, including FPT's from 2016, because the venue
   calendar is transcribed that far; where it is not, it says *not measured*.
   No surface renders `NotMeasured` as `NotHeld`, or no data as unchanged.
6. **Writes stay guarded.** The browser writes only operator state, only behind
   the operator key (ADR-027), and every write path has had a security review.
7. **Exercised live.** Each function has been run against the live stack on
   real data, and the unit, integration, frontend and Python suites and CI are
   green.

Not part of Phase 5, so not part of its definition of done: intraday data,
point-in-time (`knownAsOf`) breadth, news and screening.

### Phase 7 — declarative labelled-dataset specification

U5 defines the canonical dataset, U6 the feature and factor protocols, U9 the
run record. What none of them yet carries is a **declarative specification** of
a supervised research dataset — universe and as-of, date range, frequency, the
feature set with versions, and a forward-return **label** column — resolvable to
a manifest and reproducible from it.

This extends U5's manifest rather than introducing a parallel dataset concept.
There is one canonical dataset contract and this is a way of asking for one.

### Phase 18 — MCP and the quant tool registry

```
AI agent  →  MCP server  →  Quant Tool Registry  →  application layer
```

Each registered tool declares its id, description, input and output schemas,
data dependencies, permissions, **point-in-time requirements**, **provenance
requirements**, and a risk classification.

**Boundary, stated so the scope cannot drift.** MCP is an *interface and tool
boundary only*. No business logic lives in the MCP layer; every tool delegates
to the same application layer REST, the Python facade and the CLI use. A tool
that computes something no other interface can reach is the boundary having been
breached.

Two properties are PQT-specific and are **not** inherited from OpenBB, which has
neither: every tool takes a `knownAsOf` and every response carries provenance.
An AI that can answer *what was true on 2019-04-01* only as of 2019-04-01 is the
whole point of putting a research agent on top of a point-in-time store.

```
AI  →  OMS / live execution  =  NOT ALLOWED
```

Unchanged from the constraint already stated for Phase 18. The registry makes it
*enforceable* rather than merely stated: an agent that can call only registered
tools cannot reach an order path for which no tool exists.

---

## Definition of Done

### Gate A — Research Data Foundation · *gates Phase 5*

- **U1** — as-of reads work; no historical query can see future information
- **U2** — historical constituents queryable as of a date; survivorship addressed; coverage gaps recorded as findings
- **U3** — provider adapter works; raw data preserved; canonical mapping works; instrument identity works; **real Vietnamese trading calendar including Tet** enabled; quality findings generated **from real data**; provider capability matrix filled in with verified values; ADR-015 written
- **U4** — raw events preserved; adjustments versioned; adjusted views reproducible; implausible actions flagged
- **U5** — canonical dataset contract with manifest, schema version, dataset version and hash verification
- **Real Vietnamese market data passing through Phases 2–4 end to end**

Once Gate A passes, Phase 5 may begin.

**Passed on 11 October 2026**, declared by the operator. The evidence, criterion
by criterion: U1 and U4 by the as-of reads and announcement-aware adjustment;
U2 by VN30 membership for August 2024 to September 2026, transcribed from HOSE's
tables; U3 by the `FPT` 2016 entitlements reproduced through the engine from raw
CafeF bars; U5 by `pqt dataset export` / `verify`; and the end-to-end criterion
by the point-in-time VN30 dataset `3856e4ce77841c1a` — 15,708 rows from real
CafeF bars, every price-limit breach in them explained by a sourced entitlement.
Phase 5 and Gate B may both proceed.

### Gate B — Complete Research Foundation · *gates declaring the Upgrade COMPLETE*

- **U6** — quant abstraction with one factor end to end
- **U7** — research storage working; Redis given a job or removed from readiness
  (the Redis half is done: it holds the ingestion series lock)
- **U8** — Qlib adapter working **and provably optional**
- **U9** — experiment provenance complete, including `trial_count`
- **U10** — boundary working, with Python write access to `quant.*` **provably denied**
- Reproducibility workflow — a recorded run can be re-executed and its metrics diffed
- Dataset hashing and verification enforced on load

**Passed on 11 October 2026**, declared by the operator, and with it the
Research Foundation Upgrade is `COMPLETE`. The evidence, criterion by
criterion: U6's slice over the real VN30 export; U7's DuckDB tier and Redis
lock, each run against the live stack; U8's adapter fitting Qlib's LightGBM in
a Python 3.12 environment while the suite passes without Qlib and a planted
stray import is caught; U9's two counted runs and an identical reproduction on
the same commit; U10's `42501` on every write to `quant` as `quant_research`;
and hashes verified on every load, in .NET and Python alike.

The one cross-gate dependency is met with it: Phase 8 may complete once its
own work is done, because U9 now records `trial_count`.

---

## Documentation scope

| Document | Owns |
| --- | --- |
| This file | Phases, workstreams, gates, statuses, ownership, definition of done |
| [`sprint-plan.md`](sprint-plan.md) | Which sprint does what, and in what order — scheduling only, never scope |
| [`../architecture/data-architecture.md`](../architecture/data-architecture.md) | Temporal model, universe model, adjustment rules, dataset contract, storage tiers |
| [`../architecture/quant-research-architecture.md`](../architecture/quant-research-architecture.md) | Research protocols, pipeline, Python/.NET boundary, experiment schema, reproducibility |
| [`../architecture/qlib-integration.md`](../architecture/qlib-integration.md) | Qlib adapter boundary, ownership split, removal procedure |
| [`../architecture/advanced-research.md`](../architecture/advanced-research.md) | The five advanced research capabilities |
| [`../architecture/data-policy.md`](../architecture/data-policy.md) | Market data licensing rules, source tiers, and the provider evaluation checklist |
| [`../architecture/openbb-evaluation.md`](../architecture/openbb-evaluation.md) | The OpenBB research record, gap analysis and source-tier model |
| [`../architecture/decisions/`](../architecture/decisions/) | Decisions that were expensive to make and would be expensive to reverse |

---

## Deferred and rejected technologies

Recorded so that a future agent does not re-litigate a settled question, and so
that a reversal is a decision rather than a drift.

| Technology | Position | Reason |
| --- | --- | --- |
| TimescaleDB, ClickHouse | `DEFERRED` | No workload justifies them at current scale. Trigger to revisit is stated in U7 |
| Message broker (Kafka, RabbitMQ) | `DEFERRED` | The `research.jobs` table covers the only asynchronous need. A broker is infrastructure with no workload |
| gRPC between .NET and Python | `DEFERRED` | Revisit at Phase 18 when online serving creates a synchronous need |
| Embedded Python in the API process | Rejected | A failing experiment would take the API down, contradicting [ADR-004](../architecture/decisions/ADR-004-python-quant-layer.md) |
| Qlib as data layer, backtester or runtime | Rejected | PQT's data model carries lineage, revisions and PIT semantics that Qlib's format does not. See [ADR-017](../architecture/decisions/ADR-017-qlib-research-adapter.md) |
| Third-party backtesters as PQT's engine | Rejected | Vietnamese price bands, lot sizes and settlement are the simulation, not a detail |
| C++ for factor or indicator computation | Rejected | The numerical stack already dispatches to vectorised native code. [ADR-005](../architecture/decisions/ADR-005-cpp-performance-layer.md) requires a measurement first |
| OpenBB as a dependency, an import, or an in-process library | Rejected | `AGPL-3.0-only` against this repository's proprietary licence ([ADR-007](../architecture/decisions/ADR-007-private-proprietary-repository.md)). An `IMarketDataProvider` written against it would put an AGPL client in the PQT process, which is the specific arrangement [ADR-019](../architecture/decisions/ADR-019-openbb-boundary.md) prevents |
| OpenBB as an optional out-of-process Tier 2 collector | `DEFERRED` | No Vietnamese equity provider was identified in the reviewed catalogue, so it does nothing for Gate A. Trigger to revisit, all three required: a needed non-Vietnamese series no Vietnamese provider supplies · the operator has assessed OpenBB's terms and its data providers' terms · the `SourceCode = FILE` provenance gap has been answered. [ADR-019](../architecture/decisions/ADR-019-openbb-boundary.md) |
| PQT as an OpenBB Workspace backend | Rejected | It would make PQT a data plugin inside another product's UI, and put PQT's interaction model at the mercy of an upstream roadmap. PQT is the terminal |
| `openbb-technical`, `openbb-quantitative`, `openbb-econometrics` | Rejected | Same rule as every financial-semantics library: they encode US market structure — no price bands, no lot enforcement, no T+2.5 — and each assumption is silently wrong in Vietnam. Phase 7 owns indicators |
| LangChain, LlamaIndex | Rejected | **Neither is an OpenBB integration.** LangChain appears only in a comparison notebook and LlamaIndex not at all, so the claim that prompted the question was false. On the merits, MCP is already the agent interface and a framework with no capability behind it is a dependency for nothing |

---

## External references

OpenBB was researched from official sources on 2026-08-29 — website,
documentation and repository. The social-media post that motivated the research
is deliberately not cited as a technical authority, and several of its claims
proved false.

The full URL list, the claim-by-claim adjudication and the gap analysis are in
[`../architecture/openbb-evaluation.md`](../architecture/openbb-evaluation.md).
The decision is [ADR-019](../architecture/decisions/ADR-019-openbb-boundary.md).

| Source | URL |
| --- | --- |
| OpenBB website | https://openbb.co/ |
| GitHub repository | https://github.com/OpenBB-finance/OpenBB |
| Documentation | https://docs.openbb.co/ |

---

## What this roadmap does not claim

- It does not claim PQT has been validated against real Vietnamese market data. It has not. U3 exists for that.
- It does not claim any provider is licensed, suitable, or legally usable. ADR-015 records what has been verified and what has not.
- It does not claim the four advanced research capabilities are designed in detail. Their prerequisites are placed; their designs are not written.
- It does not claim OpenBB has been installed, run, or evaluated against its own terms or those of the data providers it connects to, and it takes no position on whether any particular use of it would be permitted.
