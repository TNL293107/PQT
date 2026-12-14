"""The ``backtest`` job: one ADR-039 replay of a feature's top quantile, as one trial.

Kept apart from :mod:`~personal_quant.worker.handlers` so each file stays under
the project's 800-line limit; it reuses that module's payload checks.

The strategy is the feature's cross-section at each rebalance of the labelled
dataset, transformed, then :class:`~personal_quant.strategies.portfolio.TopQuantile`.
The weights are fixed per rebalance, computed through the harness by the labelled
dataset (rule 1), and handed to :func:`~personal_quant.backtesting.engine.run_backtest`.

The run is recorded under ``backtest/{dataset_id}/top_quantile`` (ADR-039 rule
10). That experiment must already exist with ``holdout_periods`` set (ADR-040).
The handler reads it before running and refuses the job without it; the store
refuses the run again inside its transaction, so a backtest never auto-creates it.

Only the OOS job reads the holdout. The metrics a trial surfaces (the job
result and ``research.runs`` metrics) cover the in-sample periods only; the
artifacts keep the full series for the OOS job.

A backtest is reproduced by submitting it again: ``reproduce_run`` refuses it.

``exclude`` lists tickers left out of the universe (ADR-040 §3's drop-one-name
perturbation). Each must be exactly one instrument of the build; it leaves the
cross-section before the transform, and the sorted list is a run parameter.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from personal_quant.analytics.calibration import CostModel
from personal_quant.backtesting.artifacts import write_artifacts
from personal_quant.backtesting.engine import (
    BacktestConfig,
    BacktestResult,
    experiment_name,
    run_backtest,
)
from personal_quant.factors.transforms import TRANSFORMS
from personal_quant.research.datasets import LocalDatasetProvider
from personal_quant.research.experiments import BACKTEST, RunRecord
from personal_quant.research.history import PointInTimeError
from personal_quant.research.labelled import LabelledDataset
from personal_quant.research.protocols import FeatureEngine
from personal_quant.strategies.portfolio import TopQuantile
from personal_quant.worker.handlers import (
    _COST_FIELDS,
    _MAX_QUANTILES,
    Handler,
    JobOutcome,
    JobRejectedError,
    TrialFailedError,
    _exactly,
    _fraction,
    _labelled_payload,
    _whole,
)

__all__ = ["BACKTEST", "backtest_handler"]

CONSTRUCTOR = "TopQuantile"
"""The portfolio constructor v1 backtests: the feature's top quantile, equal weights."""

_FIELDS = frozenset(
    {
        "experiment",
        "dataset_id",
        "dataset_version",
        "feature",
        "transform_version",
        "quantiles",
        "participation",
        "initial_capital",
        "exclude",
        *_COST_FIELDS,
    }
)


def backtest_handler(
    dataset_root: Path,
    artifact_root: Path | None,
    holdouts: Callable[[str], int | None] | None,
    engines: Sequence[FeatureEngine] | None = None,
) -> Handler:
    """Build the handler that backtests one feature's top quantile (ADR-039, ADR-040).

    Args:
        dataset_root: The directory the backend exports datasets into.
        artifact_root: Where artifacts are written (``PQT_ARTIFACT_ROOT``); every
            job is refused when ``None``, since a run without its artifacts
            cannot be validated (ADR-040).
        holdouts: Reads an experiment's ``holdout_periods`` from U9; every job
            is refused when ``None``.
        engines: The features available; the catalogue's when ``None``.

    Returns:
        The handler.
    """
    provider = LocalDatasetProvider(dataset_root)

    def handle(payload: Mapping[str, Any]) -> JobOutcome:
        # A job queued before ``exclude`` existed excludes nothing.
        payload = {"exclude": [], **payload}

        if artifact_root is None:
            raise JobRejectedError(
                "PQT_ARTIFACT_ROOT is not set: a backtest's artifacts have nowhere to go."
            )

        _exactly(payload, _FIELDS)
        named, dataset_id, version, transform = _labelled_payload(payload)
        quantiles = _whole(payload, "quantiles", 0, 1, _MAX_QUANTILES)
        participation = _participation(payload["participation"])
        costs = CostModel(*(_fraction(payload, name) for name in _COST_FIELDS))
        capital = _capital(payload["initial_capital"])
        exclude = _exclusions(payload["exclude"])

        expected = experiment_name(dataset_id, CONSTRUCTOR)

        if named != expected:
            raise JobRejectedError(
                f"A {CONSTRUCTOR} backtest of {dataset_id} is a trial of '{expected}', "
                f"not '{named}'."
            )

        # Read before running (ADR-040): an unregistered experiment is refused
        # now, not after the backtest at record time.
        holdout = None if holdouts is None else holdouts(expected)

        if holdout is None:
            raise JobRejectedError(
                f"Experiment '{expected}' must exist with holdout_periods set before its first "
                "backtest trial (ADR-040). Pre-register it: pqt research experiment register."
            )

        started = datetime.now(UTC)
        labelled = LabelledDataset.open(provider, dataset_id, engines, version)
        declared = {feature.name: feature for feature in labelled.request.features}
        feature = payload["feature"]

        if feature not in declared:
            raise JobRejectedError(
                f"Dataset {dataset_id} v{version} was not built for '{feature}'; "
                f"its request names {', '.join(sorted(declared))}."
            )

        excluded = _instruments(labelled, exclude)
        strategy = f"{feature}@{declared[feature].version}:{transform}"
        config = BacktestConfig(costs=costs, participation=participation, initial_capital=capital)

        try:
            targets = _targets(labelled, feature, transform, quantiles, excluded)
            result = run_backtest(
                labelled.dataset, targets, config, strategy=strategy, constructor=CONSTRUCTOR
            )
        except PointInTimeError:
            # A feature that read what it could not have had is a defect, not a
            # trial (ADR-036 §6): the job fails with the harness's own error.
            raise
        except Exception as error:
            failed = _failed_run(expected, strategy, labelled, payload, started)
            raise TrialFailedError(error, failed) from error

        if len(result.period_returns) <= holdout:
            # Nothing is written: a run with no in-sample period has no metric to surface.
            raise JobRejectedError(
                f"The backtest has {len(result.period_returns)} period(s), no more than the "
                f"{holdout}-period holdout, so no in-sample period is left (ADR-040). Use a "
                "longer dataset."
            )

        run = replace(
            result.run,
            parameters={**result.run.parameters, "quantiles": quantiles, "exclude": exclude},
            metrics=_in_sample_metrics(result, capital, holdout),
        )
        result = replace(result, run=run)
        artifacts = write_artifacts(artifact_root, result)

        return JobOutcome(
            result={"feature": feature, "metrics": dict(run.metrics)},
            run=run,
            artifacts=artifacts,
        )

    return handle


def _targets(
    labelled: LabelledDataset,
    feature: str,
    transform: str,
    quantiles: int,
    excluded: frozenset[str] = frozenset(),
) -> dict[date, Mapping[str, float]]:
    """The feature's top quantile at each rebalance, through the harness (rule 1).

    An excluded instrument leaves the cross-section before the transform, so
    the quantiles are formed as if it were not in the universe (ADR-040 §3).
    """
    constructor = TopQuantile(quantiles)
    targets: dict[date, Mapping[str, float]] = {}

    for rebalance in labelled.rebalances(only=feature):
        section = rebalance.features[feature]
        scores = TRANSFORMS[transform]({k: x for k, x in section.items() if k not in excluded})
        targets[rebalance.session] = constructor.weights(scores) if scores else {}

    return targets


def _in_sample_metrics(result: BacktestResult, capital: Decimal, holdout: int) -> dict[str, float]:
    # The engine's metrics over the periods before the holdout. Periods run open
    # to open, so a fill at the holdout's first open belongs to the holdout.
    count = len(result.period_returns) - holdout  # at least 1: the handler checked
    growth = math.prod(1 + period.value for period in result.period_returns[:count])
    cutoff = result.period_returns[count].start
    trades = sum(1 for t in result.trades if t.filled_quantity > 0 and t.session < cutoff)

    return {
        "final_equity": float(capital) * growth,
        "total_return": growth - 1,
        "trades": float(trades),
        "periods": float(count),
    }


def _exclusions(value: object) -> list[str]:
    # Tickers, sorted, so the same set is the same trial whatever order it came in.
    if not isinstance(value, list) or not all(isinstance(t, str) and t for t in value):
        raise JobRejectedError(f"'exclude' must be a list of tickers, not {value!r}.")

    if len(set(value)) != len(value):
        raise JobRejectedError(f"'exclude' names a ticker twice: {value!r}.")

    return sorted(value)


def _instruments(labelled: LabelledDataset, tickers: Sequence[str]) -> frozenset[str]:
    # A ticker is a label at the export's as-of date (ADR-023 §4); rows are keyed by id.
    by_ticker: dict[str, list[str]] = {}

    for instrument in labelled.dataset.manifest.instruments:
        by_ticker.setdefault(instrument.ticker_at_as_of, []).append(instrument.instrument_id)

    ids = set()

    for ticker in tickers:
        found = by_ticker.get(ticker, [])

        if len(found) != 1:
            raise JobRejectedError(
                f"'{ticker}' is not exactly one instrument of dataset "
                f"{labelled.dataset.manifest.dataset_id}'s universe."
            )

        ids.add(found[0])

    return frozenset(ids)


def _participation(value: object) -> float:
    # Up to all of the signal session's volume (rule 6); bool is an int, and not a cap.
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 1:
        raise JobRejectedError(
            f"'participation' must be a fraction of volume above 0 and at most 1, not {value!r}."
        )

    return float(value)


def _capital(value: object) -> Decimal:
    # A string, so a large VND figure never passes through a binary float.
    if not isinstance(value, str):
        raise JobRejectedError(f"'initial_capital' must be a decimal string of VND, not {value!r}.")

    try:
        capital = Decimal(value)
    except InvalidOperation:
        raise JobRejectedError(f"'initial_capital' {value!r} is not a number.") from None

    if not capital.is_finite() or capital <= 0:
        raise JobRejectedError(f"'initial_capital' must be a positive amount, not {value!r}.")

    return capital


def _failed_run(
    experiment: str,
    strategy: str,
    labelled: LabelledDataset,
    payload: Mapping[str, Any],
    started: datetime,
) -> RunRecord:
    manifest = labelled.dataset.manifest
    parameters = {key: value for key, value in payload.items() if key != "experiment"}

    return RunRecord(
        experiment=experiment,
        strategy=BACKTEST,
        universe_code=manifest.universe_code,
        universe_as_of=None,
        membership=manifest.membership,
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        schema_version=manifest.schema_version,
        content_hash=manifest.content_hash,
        factor_version=strategy,
        parameters={**parameters, "strategy": strategy, "constructor": CONSTRUCTOR},
        metrics={},
        started_at=started,
        finished_at=datetime.now(UTC),
        status="failed",
    )
