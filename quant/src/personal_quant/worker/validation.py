"""The ``validation`` job: one ADR-040 method over a backtest experiment's trials.

A job names a backtest experiment and a method (``oos``, ``walk_forward``,
``perturbation``, ``regime``, ``dsr`` or ``pbo``). It reads the research store
only, never the market-data DB:

* the experiment's ``holdout_periods`` and pre-registered parameters;
* N, every non-reproduction run of the experiment, failed included
  (:func:`~personal_quant.validation.trial_count`);
* its succeeded trials, in ``trial_index`` order, and each one's
  ``period_returns`` artifact, refused unless it hashes to its row.

Only ``oos`` reads the holdout periods; every other method gets each series
with its last ``holdout_periods`` periods sliced off. The winner is the
in-sample winner over every succeeded trial, perturbations included (§1).

The result is a U9 run in ``validation/<backtest experiment>`` (strategy
``validation``), so it never adds to the backtest's N. Its parameters name the
source runs with their artifacts' SHA-256 and every input the method used, N
included, so :func:`validation_reproducer` re-executes it from the record.

Pre-registered parameters read (ADR-040), with their defaults:
``regime_lookback`` (60), ``walk_forward_train`` (8), ``walk_forward_test`` (2).

Perturbations (§3). A trial is a perturbation of the winner when its
parameters equal the winner's except, either, ``quantiles`` differs by exactly
1 (with the ``targets_hash`` that follows from it), or every cost is the
winner's x 0.5, or every cost is x 2, or ``exclude`` holds the winner's
exclusions and exactly one name more (drop one name; ``targets_hash`` follows).

Regime (§4). The index is built from the dataset build every trial read
(its content hash must match theirs). A period starts at its first fill's
open, so its regime is read at the close of the session before: the
rebalance session t, and nothing later.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

import psycopg
from psycopg import sql

from personal_quant import validation as v
from personal_quant.backtesting.artifacts import (
    ArtifactIntegrityError,
    StoredArtifact,
    read_artifact,
)
from personal_quant.research.datasets import LocalDatasetProvider
from personal_quant.research.experiments import RecordedRun, RunRecord
from personal_quant.worker.handlers import _EXPERIMENT, Handler, JobOutcome, JobRejectedError

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

__all__ = [
    "METHODS",
    "VALIDATION",
    "PostgresTrials",
    "Trial",
    "TrialReader",
    "validation_handler",
    "validation_reproducer",
]

VALIDATION = "validation"
"""The job kind, and the strategy every validation run records."""

METHODS = ("oos", "walk_forward", "perturbation", "regime", "dsr", "pbo")

_PREFIX = "validation/"
_MAX_NAME = 128
_PARTITIONS = 4  # ADR-040 §6's S
_COSTS = ("buy_fee", "sell_fee", "sell_tax", "spread", "slippage")
_SETTINGS = {"regime_lookback": (60, 1), "walk_forward_train": (8, 2), "walk_forward_test": (2, 1)}


@dataclass(frozen=True, slots=True)
class Trial:
    """A succeeded backtest trial as the store holds it."""

    run_id: UUID
    trial_index: int
    parameters: Mapping[str, Any]
    dataset_id: str
    dataset_version: int
    content_hash: str
    schema_version: int
    universe_code: str
    membership: str
    returns: StoredArtifact | None


class TrialReader(Protocol):
    """Reads what a validation job needs from the research store."""

    def registration(self, experiment: str) -> tuple[int | None, Mapping[str, Any]] | None:
        """Return the experiment's holdout and pre-registered parameters, or ``None`` if unknown."""
        ...

    def trial_count(self, experiment: str) -> int:
        """Return N: the experiment's non-reproduction runs, failed included."""
        ...

    def trials(self, experiment: str) -> Sequence[Trial]:
        """Return the experiment's succeeded non-reproduction runs, by ``trial_index``."""
        ...


class PostgresTrials:
    """Reads trials from ``research`` as ``quant_research``."""

    def __init__(self, connection: psycopg.Connection[Any], schema: str = "research") -> None:
        """Use a connection and the research schema."""
        self._connection = connection
        self._schema = schema

    def registration(self, experiment: str) -> tuple[int | None, Mapping[str, Any]] | None:
        """Return the experiment's holdout and pre-registered parameters, or ``None`` if unknown."""
        with self._connection.transaction(), self._connection.cursor() as cursor:
            cursor.execute(
                sql.SQL(
                    "SELECT holdout_periods, pre_registered_params FROM {} WHERE name = %s"
                ).format(sql.Identifier(self._schema, "experiments")),
                (experiment,),
            )
            row = cursor.fetchone()

        if row is None:
            return None

        registered = row[1] if isinstance(row[1], Mapping) else json.loads(row[1] or "{}")
        return (None if row[0] is None else int(row[0])), registered

    def trial_count(self, experiment: str) -> int:
        """Return N: the experiment's non-reproduction runs, failed included."""
        with self._connection.transaction():
            return v.trial_count(self._connection, experiment, self._schema)

    def trials(self, experiment: str) -> Sequence[Trial]:
        """Return the experiment's succeeded non-reproduction runs, by ``trial_index``."""
        with self._connection.transaction(), self._connection.cursor() as cursor:
            cursor.execute(
                sql.SQL(
                    """
                    SELECT r.id, r.trial_index, r.params, r.dataset_id, r.dataset_version,
                           r.content_hash, r.schema_version, r.universe_code, r.membership,
                           a.path, a.sha256
                    FROM {runs} r
                    JOIN {experiments} e ON e.id = r.experiment_id
                    LEFT JOIN {artifacts} a ON a.run_id = r.id AND a.kind = 'period_returns'
                    WHERE e.name = %s AND r.status = 'succeeded' AND r.reproduces_run_id IS NULL
                    ORDER BY r.trial_index
                    """
                ).format(
                    runs=sql.Identifier(self._schema, "runs"),
                    experiments=sql.Identifier(self._schema, "experiments"),
                    artifacts=sql.Identifier(self._schema, "run_artifacts"),
                ),
                (experiment,),
            )
            rows = cursor.fetchall()

        return [
            Trial(
                run_id=row[0],
                trial_index=int(row[1]),
                parameters=row[2] if isinstance(row[2], Mapping) else json.loads(row[2]),
                dataset_id=str(row[3]),
                dataset_version=int(row[4]),
                content_hash=str(row[5]),
                schema_version=int(row[6]),
                universe_code=str(row[7]),
                membership=str(row[8]),
                returns=None
                if row[9] is None
                else StoredArtifact("period_returns", row[9], row[10]),
            )
            for row in rows
        ]


@dataclass(frozen=True, slots=True)
class _Inputs:
    """Everything one method reads; recorded, so a reproduction reads the same."""

    method: str
    experiment: str
    holdout: int
    trial_count: int
    settings: Mapping[str, int]
    trials: Sequence[Trial]


def validation_handler(
    dataset_root: Path, artifact_root: Path | None, store: TrialReader | None
) -> Handler:
    """Build the handler that runs one ADR-040 method over a backtest experiment.

    Args:
        dataset_root: The directory the backend exports datasets into (``regime`` only).
        artifact_root: Where backtest artifacts are (``PQT_ARTIFACT_ROOT``); every
            job is refused when ``None``.
        store: Reads the research store; every job is refused when ``None``.

    Returns:
        The handler.
    """

    def handle(payload: Mapping[str, Any]) -> JobOutcome:
        if set(payload) != {"experiment", "method"}:
            raise JobRejectedError("A validation's payload is exactly {'experiment', 'method'}.")

        experiment, method = payload["experiment"], payload["method"]

        if method not in METHODS:
            raise JobRejectedError(f"'{method}' is not a method ({', '.join(METHODS)}).")

        if (
            not isinstance(experiment, str)
            or _EXPERIMENT.fullmatch(experiment) is None
            or len(_PREFIX + experiment) > _MAX_NAME
        ):
            raise JobRejectedError(
                f"'{experiment}' is not an experiment a validation can be recorded under."
            )

        reader, root = _ready(store, artifact_root)
        registered = reader.registration(experiment)

        if registered is None:
            raise JobRejectedError(f"No experiment '{experiment}' is recorded.")

        holdout, parameters = registered

        if holdout is None:
            raise JobRejectedError(
                f"Experiment '{experiment}' has no holdout_periods: it was never pre-registered "
                "(ADR-040), so it has no in-sample window to validate."
            )

        trials = list(reader.trials(experiment))

        if not trials:
            raise JobRejectedError(f"Experiment '{experiment}' has no succeeded trial.")

        inputs = _Inputs(
            method,
            experiment,
            holdout,
            reader.trial_count(experiment),
            _settings(parameters),
            trials,
        )
        return _execute(inputs, root, dataset_root, None)

    return handle


def validation_reproducer(
    dataset_root: Path, artifact_root: Path | None, store: TrialReader | None
) -> Callable[[RecordedRun], JobOutcome]:
    """Build the re-execution of a recorded validation run, from its recorded inputs.

    The same source runs, in the same order, whose artifacts must still hash
    to the recorded SHA-256; the same holdout, settings and N. N is the one
    read when the run was made: the store may hold more trials since, and
    a reproduction re-executes the original question.

    Args:
        dataset_root: The directory the backend exports datasets into.
        artifact_root: Where backtest artifacts are.
        store: Reads the research store.

    Returns:
        A function from the recorded run to the re-execution's outcome.
    """

    def reproduce(recorded: RecordedRun) -> JobOutcome:
        reader, root = _ready(store, artifact_root)
        p = recorded.parameters

        try:
            experiment, method = str(p["source_experiment"]), str(p["method"])
            sources = [(UUID(str(run_id)), str(sha)) for run_id, sha in p["sources"]]
            holdout, count = int(p["holdout"]), int(p["trial_count"])
            settings = {name: int(p[name]) for name in _SETTINGS if name in p}
        except (KeyError, TypeError, ValueError) as error:
            raise JobRejectedError(
                f"Run {recorded.run_id} is not a validation record: {error}."
            ) from None

        registered = reader.registration(experiment)

        if registered is None or registered[0] != holdout:
            raise JobRejectedError(
                f"Experiment '{experiment}' no longer has the holdout of {holdout} periods "
                "the run read."
            )

        if reader.trial_count(experiment) < count:
            raise JobRejectedError(
                f"Experiment '{experiment}' now has fewer than the {count} trials the run read."
            )

        held = {trial.run_id: trial for trial in reader.trials(experiment)}
        trials = []

        for run_id, sha in sources:
            trial = held.get(run_id)

            if trial is None or trial.returns is None or trial.returns.sha256 != sha:
                raise JobRejectedError(
                    f"Source run {run_id} or its period_returns artifact is not the one recorded."
                )

            trials.append(trial)

        inputs = _Inputs(method, experiment, holdout, count, settings, trials)
        return _execute(inputs, root, dataset_root, recorded.run_id)

    return reproduce


def _ready(store: TrialReader | None, artifact_root: Path | None) -> tuple[TrialReader, Path]:
    if store is None or artifact_root is None:
        raise JobRejectedError(
            "PQT_ARTIFACT_ROOT or the research store is not available: a validation reads "
            "the backtest trials' artifacts."
        )

    return store, artifact_root


def _settings(registered: Mapping[str, Any]) -> dict[str, int]:
    settings: dict[str, int] = {}

    for name, (default, low) in _SETTINGS.items():
        value = registered.get(name, default)

        if isinstance(value, bool) or not isinstance(value, int) or value < low:
            raise JobRejectedError(
                f"The pre-registered '{name}' must be a whole number of at least {low}, "
                f"not {value!r}."
            )

        settings[name] = value

    return settings


def _execute(
    inputs: _Inputs, artifact_root: Path, dataset_root: Path, reproduces: UUID | None
) -> JobOutcome:
    started = datetime.now(UTC)
    trials = inputs.trials
    builds = {(t.dataset_id, t.dataset_version, t.content_hash) for t in trials}

    if len(builds) != 1:
        raise JobRejectedError(
            f"The trials of '{inputs.experiment}' read {len(builds)} dataset builds; a validation "
            "compares trials of one build."
        )

    starts, full = _series(trials, artifact_root)

    if len(starts) <= inputs.holdout:
        raise JobRejectedError(
            f"The trials have {len(starts)} period(s), no more than the {inputs.holdout}-period "
            "holdout, so no in-sample period is left (ADR-040)."
        )

    in_sample = [series[: -inputs.holdout] for series in full]
    metrics, details, absent = _METHODS[inputs.method](
        inputs, full, in_sample, starts[: -inputs.holdout], dataset_root
    )
    first = trials[0]
    used = {
        name: inputs.settings[name]
        for name in _USES.get(inputs.method, ())
        if name in inputs.settings
    }
    run = RunRecord(
        experiment=_PREFIX + inputs.experiment,
        strategy=VALIDATION,
        universe_code=first.universe_code,
        universe_as_of=None,
        membership=first.membership,
        dataset_id=first.dataset_id,
        dataset_version=first.dataset_version,
        schema_version=first.schema_version,
        content_hash=first.content_hash,
        factor_version=f"{VALIDATION}@1:{inputs.method}",
        parameters={
            "method": inputs.method,
            "source_experiment": inputs.experiment,
            "sources": [[str(t.run_id), t.returns.sha256 if t.returns else None] for t in trials],
            "holdout": inputs.holdout,
            "trial_count": inputs.trial_count,
            **used,
        },
        metrics=metrics,
        started_at=started,
        finished_at=datetime.now(UTC),
        reproduces_run_id=reproduces,
    )

    return JobOutcome(
        result={"method": inputs.method, "metrics": metrics, "absent": absent, **details},
        run=run,
    )


def _series(trials: Sequence[Trial], root: Path) -> tuple[list[str], list[list[float]]]:
    starts: list[str] | None = None
    full: list[list[float]] = []

    for trial in trials:
        if trial.returns is None:
            raise JobRejectedError(
                f"Trial {trial.trial_index} ({trial.run_id}) has no period_returns artifact."
            )

        try:
            periods = read_artifact(root, trial.returns)
        except ArtifactIntegrityError as error:
            raise JobRejectedError(f"Trial {trial.trial_index}: {error}") from None

        these = [str(period["start"]) for period in periods]

        if starts is not None and these != starts:
            raise JobRejectedError(
                f"Trial {trial.trial_index}'s periods are not the first trial's; a validation "
                "compares trials period by period."
            )

        starts = these
        full.append([float(period["value"]) for period in periods])

    return starts or [], full


Measured = tuple[dict[str, float | None], dict[str, Any], str | None]


def _oos(inputs: _Inputs, full: list[list[float]], *_: object) -> Measured:
    result = v.out_of_sample(full, inputs.holdout)
    metrics = _numbers(result, skip={"winner"})
    metrics["winner_trial_index"] = _index(inputs, result.winner)
    return metrics, {}, result.absent


def _walk_forward(
    inputs: _Inputs, _: object, in_sample: list[list[float]], *__: object
) -> Measured:
    result = v.walk_forward(
        in_sample, inputs.settings["walk_forward_train"], inputs.settings["walk_forward_test"]
    )
    return _numbers(result), {}, result.absent


def _perturbation(
    inputs: _Inputs, _: object, in_sample: list[list[float]], *__: object
) -> Measured:
    winner = v.best_trial(in_sample)
    perturbed = _perturbations(inputs.trials, winner)

    if not perturbed:
        raise JobRejectedError(
            f"The winner, trial {inputs.trials[winner].trial_index}, has no perturbation trial "
            "(quantiles +/- 1, every cost x 0.5 or x 2, or one more name excluded; "
            "all else equal)."
        )

    result = v.perturbation(in_sample[winner], [in_sample[i] for i in perturbed])
    metrics = _numbers(result)
    metrics["winner_trial_index"] = _index(inputs, winner)
    metrics["perturbations"] = float(len(perturbed))
    return metrics, {"perturbation_trials": [inputs.trials[i].trial_index for i in perturbed]}, None


def _regime(
    inputs: _Inputs,
    _: object,
    in_sample: list[list[float]],
    starts: list[str],
    dataset_root: Path,
) -> Measured:
    first = inputs.trials[0]
    dataset = LocalDatasetProvider(dataset_root).open(first.dataset_id, first.dataset_version)

    if dataset.manifest.content_hash != first.content_hash:
        raise JobRejectedError(
            f"{first.dataset_id} v{first.dataset_version} now hashes to "
            f"{dataset.manifest.content_hash}, not the {first.content_hash} the trials read."
        )

    sessions = list(dataset.sessions)
    positions = {session: i for i, session in enumerate(sessions)}
    lookback = inputs.settings["regime_lookback"]
    index = v.member_mean_index(dataset)
    labels: list[str | None] = []

    for start in starts:
        position = positions.get(date.fromisoformat(start))

        if position is None:
            raise JobRejectedError(f"Period start {start} is not a session of the dataset.")

        # The rebalance session before the first fill: nothing later is read.
        labels.append(
            None if position == 0 else v.regime_labels(index, [position - 1], lookback)[0]
        )

    winner = v.best_trial(in_sample)
    split = v.regime_split(in_sample[winner], labels)
    metrics: dict[str, float | None] = {"winner_trial_index": _index(inputs, winner)}

    for regime, measured in split.items():
        metrics |= {f"{regime}_{name}": value for name, value in _numbers(measured).items()}

    metrics["unlabelled_periods"] = float(labels.count(None))
    reasons = [r.absent for r in split.values() if r.absent]
    return metrics, {}, "; ".join(reasons) or None


def _dsr(inputs: _Inputs, _: object, in_sample: list[list[float]], *__: object) -> Measured:
    result = v.deflated_sharpe(in_sample, inputs.trial_count)
    metrics = _numbers(result)
    metrics |= {"trial_count": float(inputs.trial_count), "succeeded": float(len(in_sample))}
    return metrics, {}, result.absent


def _pbo(inputs: _Inputs, _: object, in_sample: list[list[float]], *__: object) -> Measured:
    result = v.pbo(in_sample, _PARTITIONS)
    metrics = _numbers(result) | {"succeeded": float(len(in_sample))}
    return metrics, {}, result.absent


_METHODS: dict[str, Callable[..., Measured]] = {
    "oos": _oos,
    "walk_forward": _walk_forward,
    "perturbation": _perturbation,
    "regime": _regime,
    "dsr": _dsr,
    "pbo": _pbo,
}
_USES = {
    "walk_forward": ("walk_forward_train", "walk_forward_test"),
    "regime": ("regime_lookback",),
}


def _perturbations(trials: Sequence[Trial], winner: int) -> list[int]:
    base = trials[winner].parameters
    found = []

    for position, trial in enumerate(trials):
        if position != winner and _perturbs(base, trial.parameters):
            found.append(position)

    return found


def _perturbs(base: Mapping[str, Any], other: Mapping[str, Any]) -> bool:
    def without(params: Mapping[str, Any], *names: str) -> dict[str, Any]:
        return {k: val for k, val in params.items() if k not in names}

    # A trial recorded before ``exclude`` existed excluded nothing.
    base, other = {"exclude": [], **base}, {"exclude": [], **other}
    kept, dropped = base["exclude"], other["exclude"]

    if (
        isinstance(kept, list)
        and isinstance(dropped, list)
        and set(kept) < set(dropped)
        and len(set(dropped) - set(kept)) == 1
        and without(base, "exclude", "targets_hash") == without(other, "exclude", "targets_hash")
    ):
        return True

    low, high = base.get("quantiles"), other.get("quantiles")

    if (
        type(low) is int
        and type(high) is int
        and abs(low - high) == 1
        and without(base, "quantiles", "targets_hash")
        == without(other, "quantiles", "targets_hash")
    ):
        return True

    costs, changed = base.get("costs"), other.get("costs")

    if not isinstance(costs, Mapping) or not isinstance(changed, Mapping):
        return False

    # A resubmitted duplicate of a zero-cost winner is x 0.5 and x 2 of it: not a change.
    if (
        without(base, "costs") != without(other, "costs")
        or set(costs) != set(_COSTS)
        or dict(changed) == dict(costs)
    ):
        return False

    return any(all(changed.get(c) == costs[c] * factor for c in _COSTS) for factor in (0.5, 2.0))


def _numbers(
    result: DataclassInstance, skip: frozenset[str] | set[str] = frozenset()
) -> dict[str, float | None]:
    # A result's numeric fields as metrics; a bool as 1 or 0; absent is in the job result.
    metrics: dict[str, float | None] = {}

    for field in fields(result):
        value = getattr(result, field.name)

        if field.name in skip or field.name == "absent" or isinstance(value, str):
            continue

        metrics[field.name] = None if value is None else float(value)

    return metrics


def _index(inputs: _Inputs, position: int | None) -> float | None:
    return None if position is None else float(inputs.trials[position].trial_index)
