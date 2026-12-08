# Architecture Decision Records

Short records of decisions that were expensive to make and would be expensive
to reverse. Each states the context, the decision, what was rejected, and what
it costs.

An ADR is not updated when a decision changes. A new ADR supersedes it, so the
reasoning at the time is preserved.

| ADR                                                          | Decision                        | Status   |
| ------------------------------------------------------------ | ------------------------------- | -------- |
| [001](ADR-001-modular-monolith.md)                           | Modular monolith backend        | Accepted |
| [002](ADR-002-postgresql.md)                                 | PostgreSQL as system of record  | Accepted |
| [003](ADR-003-redis.md)                                      | Redis for cache and realtime    | Accepted |
| [004](ADR-004-python-quant-layer.md)                         | Python for quantitative work    | Accepted |
| [005](ADR-005-cpp-performance-layer.md)                      | C++ for the latency-bound path  | Accepted |
| [006](ADR-006-docker-development-environment.md)             | Docker Compose for development  | Accepted |
| [007](ADR-007-private-proprietary-repository.md)             | Private, proprietary repository | Accepted |
| [008](ADR-008-vietnam-market-first.md)                       | Vietnam market first            | Accepted |
| [009](ADR-009-instrument-identity-and-ticker-lifecycle.md)   | Instrument identity and ticker lifecycle | Accepted |
| [010](ADR-010-instrument-search-and-security-context.md)     | Instrument search, resolution and current security | Accepted |
| [011](ADR-011-market-data-ingestion.md)                      | Market data ingestion, provenance and resume state | Accepted |
| [012](ADR-012-identifier-aliases-and-provider-import.md)     | Identifier aliases and the provider import pipeline | Accepted |
| [013](ADR-013-data-quality-and-lineage.md)                   | Data quality rules, the trading calendar and lineage | Accepted |
| [014](ADR-014-corporate-actions-and-adjusted-prices.md)      | Corporate actions and adjusted prices | Accepted |
| [015](ADR-015-vietnam-market-data-provider.md)               | Vietnamese market data provider integration | Accepted |
| [016](ADR-016-python-dotnet-research-boundary.md)            | The boundary between the backend and the quant layer | Accepted |
| [017](ADR-017-qlib-research-adapter.md)                      | Qlib as a research-only adapter | Accepted |
| [018](ADR-018-point-in-time-market-bars.md)                  | Point-in-time market bars       | Accepted |
| [019](ADR-019-openbb-boundary.md)                            | OpenBB as a deferred, out-of-process data option | Accepted |
| [020](ADR-020-universe-membership-and-coverage.md)           | Universe membership and the coverage claim | Accepted |
| [021](ADR-021-raw-vietnamese-price-history.md)               | Raw Vietnamese price history, superseding ADR-015's source landscape | Accepted |
| [022](ADR-022-announcement-aware-adjustment.md)              | Announcement-aware adjustment, closing ADR-018's stated gap | Accepted |
| [023](ADR-023-canonical-dataset-contract.md)                 | The canonical dataset contract PQT owns | Accepted |
| [024](ADR-024-point-in-time-dataset-membership.md)           | Point-in-time membership in the canonical dataset | Accepted |
| [025](ADR-025-dataset-history-rows.md)                       | History rows in the canonical dataset, extending ADR-024 | Accepted |
| [026](ADR-026-market-intelligence-terminal.md)               | The Market Intelligence Terminal's scope and first slices | Accepted |
| [027](ADR-027-operator-write-path.md)                        | The first write path from a browser — an operator key | Accepted |
| [028](ADR-028-venue-history.md)                             | Venue history — judging each session by the venue it traded on | Accepted |
| [029](ADR-029-fundamentals-source.md)                        | Fundamentals source — the disclosure record says when, the filing says what | Accepted |
| [030](ADR-030-point-in-time-ratios.md)                      | Point-in-time ratios and the share count behind them | Accepted, partly superseded by 032 |
| [031](ADR-031-fundamentals-in-the-dataset.md)               | Fundamentals in the canonical dataset (manifest v4) | Accepted |
| [032](ADR-032-ratios-version-2.md)                          | Ratios version 2: capital steps without an action, recorded dividend coverage | Accepted |
| [033](ADR-033-feature-catalogue.md)                         | The feature catalogue: what an entry declares, and the first eight | Accepted |
| [034](ADR-034-labelled-dataset-spec.md)                     | The labelled-dataset specification: a request recorded in the manifest (v5) | Accepted |
| [035](ADR-035-cross-sectional-transforms.md)               | Cross-sectional transforms: winsorise and z-score per rebalance, versioned | Accepted |
| [036](ADR-036-factor-evaluation-job.md)                     | The factor evaluation job: one run per trial on a labelled dataset | Accepted |
| [037](ADR-037-calibration-and-expected-value.md)            | The probability-calibration and expected-value substrate | Accepted |
| [038](ADR-038-fiscal-2026-non-bank-source.md)              | Values for non-bank statements from fiscal 2026: IDS dates them, a vendor supplies them | Accepted |
| [039](ADR-039-backtester-semantics.md)                  | Backtester semantics under Vietnamese market rules | Accepted |
| [040](ADR-040-research-validation.md)                    | Research validation: OOS, walk-forward, perturbation, regimes, DSR, PBO | Proposed |
| [041](ADR-041-real-figures-in-a-test-fixture.md)            | Four real figures in a test fixture: what happened and the check that prevents it | Accepted |

## Format

```markdown
# ADR-NNN: Title

Status | Date | Phase

## Context      what forced a decision
## Decision     what was decided
## Alternatives what else was considered
## Reasoning    why this one
## Trade-offs   what it costs
## Consequences what must now be true
```
