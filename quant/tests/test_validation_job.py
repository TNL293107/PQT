"""The ``validation`` job (sprint 13 phase 2): one ADR-040 method over a backtest's trials.

Every number is invented (ADR-041). Return series are drawn from a seeded
``random.Random``; each method's statistic is checked against the module
function on the window ADR-040 gives it, so these tests check the job's
wiring (what it reads, slices, refuses and records), and
``test_validation_controls.py`` checks the statistics. The database tests
build the research schema from ``fixtures/research_schema.sql`` in a
throwaway schema and are skipped without ``PQT_TEST_DATABASE_URL``.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import uuid
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql

from personal_quant import validation as v
from personal_quant.backtesting.artifacts import StoredArtifact, insert_artifacts
from personal_quant.research.datasets import LocalDatasetProvider
from personal_quant.research.experiments import RecordedRun, RunRecord, RunStore, insert_run
from personal_quant.worker.handlers import (
    REPRODUCE_RUN,
    JobOutcome,
    JobRejectedError,
    default_handlers,
    reproduce_run_handler,
)
from personal_quant.worker.queue import Job, PostgresJobQueue
from personal_quant.worker.validation import (
    VALIDATION,
    PostgresTrials,
    Trial,
    validation_handler,
    validation_reproducer,
)
from synthetic import SyntheticBar, SyntheticDataset, weekdays, write_dataset

EXPERIMENT = "backtest/c0ffee0123456789/top_quantile"
HASH = "a" * 64
HOLDOUT = 8
T = 24  # 16 in-sample + 8 held out
SESSIONS = weekdays(date(2027, 1, 4), 140)
STARTS = SESSIONS[20::5][:T]  # every fifth session, from the 21st
COSTS = {
    "buy_fee": 0.0015,
    "sell_fee": 0.0016,
    "sell_tax": 0.001,
    "spread": 0.0012,
    "slippage": 0.0007,
}
BASE = {
    "strategy": "momentum_3_0@1:raw",
    "constructor": "TopQuantile",
    "quantiles": 5,
    "targets_hash": "t5",
    "costs": COSTS,
    "participation": 0.1,
    "initial_capital": "100000000",
    "lot": 100,
    "settle_days": 2,
}


def _costs(factor: float) -> dict[str, float]:
    return {name: value * factor for name, value in COSTS.items()}


def _write(root: Path, run_id: uuid.UUID, values: Sequence[float], starts: Sequence[date]) -> str:
    rows = [
        {"start": s.isoformat(), "end": s.isoformat(), "value": x}
        for s, x in zip(starts, values, strict=True)
    ]
    payload = json.dumps(rows, separators=(",", ":"), sort_keys=True).encode("utf-8")
    path = root / "runs" / str(run_id) / "period_returns.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


class _Store:
    """The research store in memory: one experiment and its trials."""

    def __init__(
        self,
        root: Path,
        series: Sequence[Sequence[float]],
        *,
        holdout: int | None = HOLDOUT,
        registered: Mapping[str, Any] | None = None,
        failed: int = 1,
        params: Sequence[Mapping[str, Any]] | None = None,
        content_hash: str = HASH,
    ) -> None:
        self.holdout = holdout
        self.registered = dict(registered or {"holdout": HOLDOUT})
        self.failed = failed
        self.held: list[Trial] = []

        for index, values in enumerate(series, start=1):
            run_id = uuid.uuid4()
            sha = _write(root, run_id, values, STARTS[: len(values)])
            self.held.append(
                Trial(
                    run_id=run_id,
                    trial_index=index,
                    parameters=params[index - 1] if params else {**BASE, "seed": index},
                    dataset_id="c0ffee0123456789",
                    dataset_version=1,
                    content_hash=content_hash,
                    schema_version=5,
                    universe_code="TEST30",
                    membership="point_in_time",
                    returns=StoredArtifact(
                        "period_returns", f"runs/{run_id}/period_returns.json", sha
                    ),
                )
            )

    def registration(self, experiment: str) -> tuple[int | None, Mapping[str, Any]] | None:
        return (self.holdout, self.registered) if experiment == EXPERIMENT else None

    def trial_count(self, experiment: str) -> int:
        return len(self.held) + self.failed

    def trials(self, experiment: str) -> Sequence[Trial]:
        return list(self.held) if experiment == EXPERIMENT else []


def _artifact(trial: Trial) -> StoredArtifact:
    assert trial.returns is not None
    return trial.returns


def _noise(seed: int, trials: int = 6, periods: int = T) -> list[list[float]]:
    rng = random.Random(seed)  # noqa: S311 - seeded test draws, not a secret
    return [[rng.gauss(0.002, 0.04) for _ in range(periods)] for _ in range(trials)]


def _validate(tmp_path: Path, store: _Store, method: str, **payload: Any) -> JobOutcome:  # noqa: ANN401
    handler = validation_handler(tmp_path / "datasets", tmp_path, store)
    return handler({"experiment": EXPERIMENT, "method": method, **payload})


# --- each method, on the window ADR-040 gives it ---------------------------------


def test_oos_reads_the_full_window_and_the_others_the_in_sample_one(tmp_path: Path) -> None:
    series = _noise(1)
    store = _Store(tmp_path, series)
    ins = [s[:-HOLDOUT] for s in series]

    oos = _validate(tmp_path, store, "oos").result["metrics"]
    expected = v.out_of_sample(series, HOLDOUT)
    assert oos["oos_mean"] == expected.oos_mean
    assert oos["in_sample_sharpe"] == expected.in_sample_sharpe
    assert expected.winner is not None
    assert oos["winner_trial_index"] == float(expected.winner + 1)

    wf = _validate(tmp_path, store, "walk_forward").result["metrics"]
    assert wf == {
        "mean": v.walk_forward(ins).mean,
        "sharpe": v.walk_forward(ins).sharpe,
        "folds": 4.0,
    }

    dsr = _validate(tmp_path, store, "dsr").result["metrics"]
    assert dsr["value"] == v.deflated_sharpe(ins, 7).value
    assert (dsr["sample"], dsr["trial_count"], dsr["succeeded"]) == (16.0, 7.0, 6.0)

    pbo = _validate(tmp_path, store, "pbo").result["metrics"]
    assert (pbo["value"], pbo["sample"]) == (v.pbo(ins, 4).value, 6.0)


@pytest.mark.parametrize("method", ["walk_forward", "dsr", "pbo", "perturbation", "regime"])
def test_a_change_inside_the_holdout_moves_only_oos(tmp_path: Path, method: str) -> None:
    # Only the in-sample loser's holdout is lifted; every other one is dropped, so a
    # method that picked its winner on the full window would pick that loser.
    series = _noise(2)
    ins = [s[:-HOLDOUT] for s in series]
    loser = min(range(len(ins)), key=lambda i: v.sharpe(ins[i]))
    moved = [
        s[:-HOLDOUT] + [x + (0.5 if i == loser else -0.5) for x in s[-HOLDOUT:]]
        for i, s in enumerate(series)
    ]
    # A cost ladder: every trial has a x 2 neighbour, so any winner has a perturbation.
    params = [{**BASE, "costs": _costs(2.0**i)} for i in range(len(series))]
    registered = {"holdout": HOLDOUT, "regime_lookback": 10}
    measured = {}

    for name, values in (("a", series), ("b", moved)):
        content_hash = _dataset(tmp_path / name / "datasets", _bars())
        store = _Store(
            tmp_path / name, values, registered=registered, params=params, content_hash=content_hash
        )
        measured[name] = [
            _validate(tmp_path / name, store, m).result["metrics"] for m in (method, "oos")
        ]

    assert measured["a"][0] == measured["b"][0]
    assert measured["a"][1] != measured["b"][1]


def test_the_walk_forward_windows_come_from_the_pre_registration(tmp_path: Path) -> None:
    series = _noise(3)
    registered = {"holdout": HOLDOUT, "walk_forward_train": 6, "walk_forward_test": 3}
    store = _Store(tmp_path, series, registered=registered)

    outcome = _validate(tmp_path, store, "walk_forward")

    assert outcome.result["metrics"]["folds"] == 3.0  # (16 - 6) // 3
    assert outcome.run is not None
    assert outcome.run.parameters["walk_forward_train"] == 6


def test_a_method_below_its_floor_records_absent_with_the_reason(tmp_path: Path) -> None:
    # 9 periods, holdout 8: one in-sample period, under every floor.
    store = _Store(tmp_path, _noise(4, periods=9))

    outcome = _validate(tmp_path, store, "dsr")

    assert outcome.result["metrics"]["value"] is None
    assert "T >= 12" in outcome.result["absent"]


# --- the run it records ------------------------------------------------------------


def test_a_validation_is_a_run_of_its_own_experiment_naming_its_inputs(tmp_path: Path) -> None:
    store = _Store(tmp_path, _noise(5))

    outcome = _validate(tmp_path, store, "pbo")

    run = outcome.run
    assert run is not None
    assert (run.experiment, run.strategy) == (f"validation/{EXPERIMENT}", VALIDATION)
    assert run.reproduces_run_id is None
    assert run.content_hash == HASH
    assert run.parameters["sources"] == [[str(t.run_id), _artifact(t).sha256] for t in store.held]
    assert (run.parameters["holdout"], run.parameters["trial_count"]) == (HOLDOUT, 7)
    assert run.metrics == outcome.result["metrics"]


# --- refusals, before anything is written --------------------------------------------


@pytest.mark.parametrize(
    ("payload", "named"),
    [
        ({"experiment": EXPERIMENT}, "exactly"),
        ({"experiment": EXPERIMENT, "method": "oos", "x": 1}, "exactly"),
        ({"experiment": EXPERIMENT, "method": "sharpe"}, "not a method"),
        ({"experiment": "Not An Experiment", "method": "oos"}, "not an experiment"),
        ({"experiment": "backtest/" + "x" * 115, "method": "oos"}, "not an experiment"),
        # validation/ + 117 characters is 128, the most a name may have; 118 is one over.
        ({"experiment": "backtest/" + "x" * 108, "method": "oos"}, "No experiment"),
        ({"experiment": "backtest/" + "x" * 109, "method": "oos"}, "not an experiment"),
        ({"experiment": "backtest/unknown/top_quantile", "method": "oos"}, "No experiment"),
    ],
)
def test_a_payload_the_job_cannot_use_is_refused(
    tmp_path: Path, payload: dict[str, Any], named: str
) -> None:
    handler = validation_handler(tmp_path, tmp_path, _Store(tmp_path, _noise(6)))

    with pytest.raises(JobRejectedError, match=named):
        handler(payload)


def test_an_experiment_never_pre_registered_is_refused(tmp_path: Path) -> None:
    with pytest.raises(JobRejectedError, match="holdout_periods"):
        _validate(tmp_path, _Store(tmp_path, _noise(7), holdout=None), "oos")


def test_an_experiment_without_a_succeeded_trial_is_refused(tmp_path: Path) -> None:
    with pytest.raises(JobRejectedError, match="no succeeded trial"):
        _validate(tmp_path, _Store(tmp_path, []), "oos")


def test_a_tampered_artifact_is_refused(tmp_path: Path) -> None:
    store = _Store(tmp_path, _noise(8))
    path = tmp_path / _artifact(store.held[2]).path
    path.write_bytes(path.read_bytes().replace(b'"value":', b'"value": ', 1))

    with pytest.raises(JobRejectedError, match=r"Trial 3: .*hashes to"):
        _validate(tmp_path, store, "pbo")


def test_a_trial_without_its_artifact_is_refused(tmp_path: Path) -> None:
    store = _Store(tmp_path, _noise(9))
    store.held[1] = replace(store.held[1], returns=None)

    with pytest.raises(JobRejectedError, match="no period_returns artifact"):
        _validate(tmp_path, store, "dsr")


def test_trials_of_two_dataset_builds_are_refused(tmp_path: Path) -> None:
    store = _Store(tmp_path, _noise(10))
    store.held[0] = replace(store.held[0], content_hash="b" * 64)

    with pytest.raises(JobRejectedError, match="2 dataset builds"):
        _validate(tmp_path, store, "pbo")


def test_trials_over_different_periods_are_refused(tmp_path: Path) -> None:
    series = _noise(11)
    store = _Store(tmp_path, [*series[:-1], series[-1][:-1]])

    with pytest.raises(JobRejectedError, match="periods are not the first trial's"):
        _validate(tmp_path, store, "pbo")


def test_trials_over_the_same_number_of_periods_from_other_sessions_are_refused(
    tmp_path: Path,
) -> None:
    store = _Store(tmp_path, _noise(26))
    last = store.held[-1]
    sha = _write(tmp_path, last.run_id, _noise(26)[-1], SESSIONS[21::5][:T])
    store.held[-1] = replace(last, returns=replace(_artifact(last), sha256=sha))

    with pytest.raises(JobRejectedError, match="periods are not the first trial's"):
        _validate(tmp_path, store, "pbo")


def test_trials_with_no_period_before_the_holdout_are_refused(tmp_path: Path) -> None:
    with pytest.raises(JobRejectedError, match="no in-sample period"):
        _validate(tmp_path, _Store(tmp_path, _noise(12, periods=HOLDOUT)), "pbo")


@pytest.mark.parametrize(
    "registered",
    [{"walk_forward_train": 1}, {"walk_forward_test": True}, {"regime_lookback": "60"}],
)
def test_an_unusable_pre_registered_setting_is_refused(
    tmp_path: Path, registered: dict[str, Any]
) -> None:
    store = _Store(tmp_path, _noise(13), registered=registered)

    with pytest.raises(JobRejectedError, match="pre-registered"):
        _validate(tmp_path, store, "walk_forward")


@pytest.mark.parametrize(("root", "store"), [(None, True), (Path("."), False)])
def test_without_the_artifacts_or_the_store_every_validation_is_refused(
    tmp_path: Path, root: Path | None, store: bool
) -> None:
    held = _Store(tmp_path, _noise(14)) if store else None

    with pytest.raises(JobRejectedError, match="PQT_ARTIFACT_ROOT"):
        validation_handler(tmp_path, root, held)({"experiment": EXPERIMENT, "method": "oos"})


# --- perturbation: identified from the run parameters ---------------------------------


def _perturbation_store(root: Path, extra: Sequence[Mapping[str, Any]]) -> _Store:
    # Trial 1 is the winner by far; the others are what the test names.
    rng = random.Random(15)  # noqa: S311
    winner = [0.03 + rng.gauss(0, 0.01) for _ in range(T)]
    others = [[rng.gauss(0, 0.04) for _ in range(T)] for _ in extra]
    return _Store(root, [winner, *others], params=[BASE, *extra])


def test_perturbations_are_the_quantile_and_cost_neighbours_of_the_winner(tmp_path: Path) -> None:
    neighbours = [
        {**BASE, "quantiles": 4, "targets_hash": "t4"},
        {**BASE, "quantiles": 6, "targets_hash": "t6"},
        {**BASE, "costs": _costs(0.5)},
        {**BASE, "costs": _costs(2.0)},
    ]
    strangers = [
        {**BASE, "quantiles": 7, "targets_hash": "t7"},  # two away
        {**BASE, "quantiles": 4, "targets_hash": "t4", "participation": 0.2},  # two changes
        {**BASE, "costs": {**_costs(0.5), "sell_tax": 0.001}},  # not every cost
        {**BASE, "participation": 0.05},  # not a perturbation ADR-040 defines
        {**BASE, "costs": _costs(0.5), "participation": 0.2},  # a cost and another change
        {**BASE, "targets_hash": "t5b"},  # quantiles differ by 0
    ]
    store = _perturbation_store(tmp_path, [*neighbours, *strangers])

    outcome = _validate(tmp_path, store, "perturbation")

    assert outcome.result["perturbation_trials"] == [2, 3, 4, 5]
    metrics = outcome.result["metrics"]
    assert (metrics["winner_trial_index"], metrics["perturbations"]) == (1.0, 4.0)
    assert metrics["collapses"] in (0.0, 1.0)


def test_a_trial_excluding_one_more_name_than_the_winner_is_a_perturbation(
    tmp_path: Path,
) -> None:
    # The winner was recorded before exclude existed: it excluded nothing.
    neighbours = [
        {**BASE, "exclude": ["AAA"], "targets_hash": "x1"},
        {**BASE, "exclude": ["FFF"], "targets_hash": "x6"},
    ]
    strangers = [
        {**BASE, "exclude": ["AAA", "BBB"], "targets_hash": "x12"},  # two names
        {**BASE, "exclude": ["AAA"], "targets_hash": "x1", "quantiles": 4},  # two changes
        {**BASE, "exclude": [], "targets_hash": "t5", "participation": 0.05},
    ]
    store = _perturbation_store(tmp_path, [*neighbours, *strangers])

    outcome = _validate(tmp_path, store, "perturbation")

    assert outcome.result["perturbation_trials"] == [2, 3]


def test_a_trial_recorded_before_exclude_existed_counts_as_excluding_nothing(
    tmp_path: Path,
) -> None:
    # The winner was recorded with exclude []; its neighbours before the field existed.
    winner = {**BASE, "exclude": []}
    legacy = [
        {**BASE, "quantiles": 4, "targets_hash": "t4"},  # no exclude key: a neighbour
        {**BASE, "costs": _costs(2.0)},  # no exclude key: a neighbour
    ]
    rng = random.Random(30)  # noqa: S311
    series = [[0.03 + rng.gauss(0, 0.01) for _ in range(T)]]
    series += [[rng.gauss(0, 0.04) for _ in range(T)] for _ in legacy]
    store = _Store(tmp_path, series, params=[winner, *legacy])

    assert _validate(tmp_path, store, "perturbation").result["perturbation_trials"] == [2, 3]


def test_dropping_one_name_is_counted_from_the_winner_s_own_exclusions(tmp_path: Path) -> None:
    winner = {**BASE, "exclude": ["AAA"], "targets_hash": "x1"}
    others = [
        {**BASE, "exclude": ["AAA", "CCC"], "targets_hash": "x13"},  # one more: yes
        {**BASE, "exclude": [], "targets_hash": "t5"},  # one fewer: no
        {**BASE, "exclude": ["CCC"], "targets_hash": "x3"},  # a different one: no
    ]
    rng = random.Random(25)  # noqa: S311
    series = [[0.03 + rng.gauss(0, 0.01) for _ in range(T)]]
    series += [[rng.gauss(0, 0.04) for _ in range(T)] for _ in others]
    store = _Store(tmp_path, series, params=[winner, *others])

    assert _validate(tmp_path, store, "perturbation").result["perturbation_trials"] == [2]


def test_the_perturbations_are_the_in_sample_winner_s_whatever_its_position(
    tmp_path: Path,
) -> None:
    # The winner is the last trial; the first is its quantile neighbour, and the
    # second is nobody's.
    rng = random.Random(27)  # noqa: S311
    series = [[rng.gauss(0, 0.04) for _ in range(T)] for _ in range(2)]
    series.append([0.03 + rng.gauss(0, 0.01) for _ in range(T)])
    params = [
        {**BASE, "quantiles": 6, "targets_hash": "t6"},
        {**BASE, "participation": 0.05},
        BASE,
    ]
    store = _Store(tmp_path, series, params=params)

    outcome = _validate(tmp_path, store, "perturbation")

    assert outcome.result["metrics"]["winner_trial_index"] == 3.0
    assert outcome.result["perturbation_trials"] == [1]


def test_a_resubmitted_duplicate_of_a_zero_cost_winner_is_not_its_perturbation(
    tmp_path: Path,
) -> None:
    # x 0.5 and x 2 of zero are zero: without the check the duplicate would count.
    frictionless = {**BASE, "costs": dict.fromkeys(COSTS, 0.0)}
    store = _perturbation_store(tmp_path, [frictionless])
    store.held[0] = replace(store.held[0], parameters=frictionless)

    with pytest.raises(JobRejectedError, match="no perturbation trial"):
        _validate(tmp_path, store, "perturbation")


def test_a_winner_without_a_perturbation_is_refused(tmp_path: Path) -> None:
    store = _perturbation_store(tmp_path, [{**BASE, "participation": 0.05}])

    with pytest.raises(JobRejectedError, match="no perturbation trial"):
        _validate(tmp_path, store, "perturbation")


# --- regime: the member-mean index, point in time -----------------------------------

NAMES = ("aaa", "bbb", "ccc")
JOINS = 50  # ccc's first member session


def _bars(shock_after: int | None = None) -> list[SyntheticBar]:
    rng = random.Random(16)  # noqa: S311
    bars = []

    for name in NAMES:
        price = 20_000.0

        for index, session in enumerate(SESSIONS):
            if index:
                price *= 1 + rng.gauss(0.0, 0.02)

            close = price * (3 if shock_after is not None and index > shock_after else 1)
            # The open differs from the close, so an index read from the open is caught.
            bars.append(
                SyntheticBar(
                    name,
                    session,
                    Decimal(str(round(close, -1))),
                    open=Decimal(str(round(close * 0.98, -1))),
                )
            )

    return bars


def _dataset(root: Path, bars: list[SyntheticBar]) -> str:
    write_dataset(
        root,
        SyntheticDataset(
            dataset_id="c0ffee0123456789",
            bars=bars,
            spells={
                "aaa": [(SESSIONS[0], None)],
                "bbb": [(SESSIONS[0], None)],
                "ccc": [(SESSIONS[JOINS], None)],
            },
            # ccc has bars before it joins, as history: data, never membership.
            history_sessions=JOINS,
            history_from={"ccc": SESSIONS[0]},
        ),
    )
    return LocalDatasetProvider(root).open("c0ffee0123456789", 1).manifest.content_hash


def test_the_member_index_compounds_the_members_mean_daily_return(tmp_path: Path) -> None:
    _dataset(tmp_path, _bars())
    dataset = LocalDatasetProvider(tmp_path).open("c0ffee0123456789", 1)
    closes = {name: dataset.bars_of(name) for name in NAMES}

    index = v.member_mean_index(dataset)

    # Session 51: ccc joined at 50, so all three have both bars.
    s0, s1 = SESSIONS[50], SESSIONS[51]
    mean = sum(float(closes[n][s1].close / closes[n][s0].close) - 1 for n in NAMES) / 3
    assert index[0] == 1.0
    assert index[51] == pytest.approx(index[50] * (1 + mean), rel=1e-12)
    # Session 10: ccc has bars but is not a member yet, so it is left out.
    assert SESSIONS[10] in closes["ccc"]
    assert "ccc" not in dataset.members_on(SESSIONS[10])
    s0, s1 = SESSIONS[9], SESSIONS[10]
    mean = sum(float(closes[n][s1].close / closes[n][s0].close) - 1 for n in NAMES[:2]) / 2
    assert index[10] == pytest.approx(index[9] * (1 + mean), rel=1e-12)


def test_a_joiner_s_return_into_its_first_member_session_counts(tmp_path: Path) -> None:
    # Ruling: the members are those on the session whose return is measured. ccc
    # joins at session 50, so its 49 -> 50 return is in the mean; the members of 49
    # would leave it out.
    _dataset(tmp_path, _bars())
    dataset = LocalDatasetProvider(tmp_path).open("c0ffee0123456789", 1)
    closes = {name: dataset.bars_of(name) for name in NAMES}
    s0, s1 = SESSIONS[JOINS - 1], SESSIONS[JOINS]
    assert "ccc" not in dataset.members_on(s0)
    assert "ccc" in dataset.members_on(s1)

    index = v.member_mean_index(dataset)

    mean = sum(float(closes[n][s1].close / closes[n][s0].close) - 1 for n in NAMES) / 3
    assert index[JOINS] == pytest.approx(index[JOINS - 1] * (1 + mean), rel=1e-12)


def test_the_index_at_a_session_never_reads_a_later_bar(tmp_path: Path) -> None:
    _dataset(tmp_path / "a", _bars())
    _dataset(tmp_path / "b", _bars(shock_after=70))
    a = v.member_mean_index(LocalDatasetProvider(tmp_path / "a").open("c0ffee0123456789", 1))
    b = v.member_mean_index(LocalDatasetProvider(tmp_path / "b").open("c0ffee0123456789", 1))

    assert a[:71] == b[:71]
    assert a[71] != b[71]


def test_a_regime_job_labels_each_period_at_the_session_before_its_first_fill(
    tmp_path: Path,
) -> None:
    content_hash = _dataset(tmp_path / "datasets", _bars())
    series = _noise(17)
    registered = {"holdout": HOLDOUT, "regime_lookback": 10}
    store = _Store(tmp_path, series, registered=registered, content_hash=content_hash)

    outcome = _validate(tmp_path, store, "regime")

    dataset = LocalDatasetProvider(tmp_path / "datasets").open("c0ffee0123456789", 1)
    index = v.member_mean_index(dataset)
    positions = [SESSIONS.index(s) - 1 for s in STARTS[: T - HOLDOUT]]
    labels = v.regime_labels(index, positions, 10)
    ins = [s[:-HOLDOUT] for s in series]
    split = v.regime_split(ins[v.best_trial(ins)], labels)
    metrics = outcome.result["metrics"]
    assert metrics["up_periods"] == split["up"].periods
    assert metrics["down_mean"] == split["down"].mean
    assert metrics["unlabelled_periods"] == 0.0
    assert outcome.run is not None
    assert outcome.run.parameters["regime_lookback"] == 10


def test_a_period_whose_regime_moves_after_its_rebalance_keeps_its_label(tmp_path: Path) -> None:
    # Every bar after the last in-sample start is shocked: the labels stand.
    last = SESSIONS.index(STARTS[T - HOLDOUT - 1])
    series = _noise(18)
    registered = {"holdout": HOLDOUT, "regime_lookback": 10}
    outcomes = []

    for name, shock in (("a", None), ("b", last - 1)):
        content_hash = _dataset(tmp_path / name / "datasets", _bars(shock))
        store = _Store(tmp_path / name, series, registered=registered, content_hash=content_hash)
        outcomes.append(_validate(tmp_path / name, store, "regime").result["metrics"])

    assert outcomes[0] == outcomes[1]


def test_a_regime_over_a_changed_dataset_is_refused(tmp_path: Path) -> None:
    _dataset(tmp_path / "datasets", _bars())
    store = _Store(tmp_path, _noise(19), registered={"holdout": HOLDOUT, "regime_lookback": 10})

    with pytest.raises(JobRejectedError, match="now hashes to"):
        _validate(tmp_path, store, "regime")


# --- reproduction ----------------------------------------------------------------------


def _recorded(outcome: JobOutcome) -> RecordedRun:
    run = outcome.run
    assert run is not None
    return RecordedRun(
        run.run_id,
        run.experiment,
        run.strategy,
        run.status,
        run.dataset_id,
        run.dataset_version,
        run.content_hash,
        run.factor_version,
        json.loads(json.dumps(run.parameters)),  # as jsonb returns it
        dict(run.metrics),
        run.commit,
    )


@pytest.mark.parametrize("method", ["oos", "walk_forward", "dsr", "pbo"])
def test_a_reproduction_from_the_record_is_identical(tmp_path: Path, method: str) -> None:
    store = _Store(tmp_path, _noise(20))
    recorded = _recorded(_validate(tmp_path, store, method))

    # More trials since: the reproduction still reads the recorded ones and N.
    store.held.append(replace(store.held[0], run_id=uuid.uuid4(), trial_index=99))
    store.failed += 3
    again = validation_reproducer(tmp_path, tmp_path, store)(recorded)

    assert again.run is not None
    assert dict(again.run.metrics) == recorded.metrics
    assert again.run.reproduces_run_id == recorded.run_id


def test_reproduce_run_routes_a_validation_run_and_finds_it_identical(tmp_path: Path) -> None:
    store = _Store(tmp_path, _noise(21))
    recorded = _recorded(_validate(tmp_path, store, "pbo"))

    class _Runs:
        def load(self, run_id: uuid.UUID) -> RecordedRun | None:
            return recorded if run_id == recorded.run_id else None

    handler = reproduce_run_handler(
        tmp_path, _Runs(), None, {VALIDATION: validation_reproducer(tmp_path, tmp_path, store)}
    )
    outcome = handler({"run_id": str(recorded.run_id)})

    assert outcome.result["identical"] is True
    assert outcome.run is not None
    assert outcome.run.reproduces_run_id == recorded.run_id


def test_the_worker_s_reproduce_run_routes_a_validation_run(tmp_path: Path) -> None:
    # Through default_handlers, as the worker builds them: without the routing,
    # every validation reproduction in production would be refused.
    store = _Store(tmp_path, _noise(28))
    recorded = _recorded(_validate(tmp_path, store, "dsr"))

    class _Runs:
        def load(self, run_id: uuid.UUID) -> RecordedRun | None:
            return recorded if run_id == recorded.run_id else None

    handlers = default_handlers(tmp_path, _Runs(), tmp_path, lambda _: HOLDOUT, store)
    outcome = handlers[REPRODUCE_RUN]({"run_id": str(recorded.run_id)})

    assert outcome.result["identical"] is True


@pytest.mark.parametrize("change", ["artifact", "source", "holdout", "fewer_trials"])
def test_a_reproduction_whose_inputs_changed_is_refused(tmp_path: Path, change: str) -> None:
    store = _Store(tmp_path, _noise(22))
    recorded = _recorded(_validate(tmp_path, store, "dsr"))

    if change == "artifact":
        # Rewritten whole: the file and its row agree, but it is not the one recorded.
        trial = store.held[0]
        sha = _write(tmp_path, trial.run_id, [0.01] * T, STARTS)
        store.held[0] = replace(trial, returns=replace(_artifact(trial), sha256=sha))
    elif change == "source":
        store.held.pop()
    elif change == "holdout":
        store.holdout = HOLDOUT + 1
    else:
        store.failed -= 1

    with pytest.raises(JobRejectedError):
        validation_reproducer(tmp_path, tmp_path, store)(recorded)


# --- against PostgreSQL: N from U9, the run recorded apart, reproduced ----------------

DATABASE_URL = os.environ.get("PQT_TEST_DATABASE_URL", "")
FIXTURE = Path(__file__).parent / "fixtures" / "research_schema.sql"
needs_database = pytest.mark.skipif(
    not DATABASE_URL, reason="Set PQT_TEST_DATABASE_URL to a PostgreSQL database."
)


@pytest.fixture
def schema() -> Iterator[str]:
    """Create a throwaway copy of the research schema and drop it afterwards."""
    name = f"research_test_{uuid.uuid4().hex[:12]}"
    ddl = re.sub(r"\bresearch(?=[.;])", name, FIXTURE.read_text(encoding="utf-8"))

    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(ddl)

    yield name

    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


def _backtest(status: str = "succeeded", **changes: Any) -> RunRecord:  # noqa: ANN401
    now = datetime.now(UTC)
    record = RunRecord(
        experiment=EXPERIMENT,
        strategy="backtest",
        universe_code="TEST30",
        universe_as_of=None,
        membership="point_in_time",
        dataset_id="c0ffee0123456789",
        dataset_version=1,
        schema_version=5,
        content_hash=HASH,
        factor_version="momentum_3_0@1:raw",
        parameters=BASE,
        metrics={"final_equity": 1.0},
        started_at=now,
        finished_at=now,
        status=status,
    )
    return replace(record, **changes)


@needs_database
def test_a_validation_job_end_to_end_reads_u9_records_apart_and_reproduces(
    schema: str, tmp_path: Path
) -> None:
    series = _noise(23)

    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute(
            sql.SQL(
                "INSERT INTO {} (id, name, created_at_utc, holdout_periods, pre_registered_params) "
                "VALUES (%s, %s, now(), %s, %s)"
            ).format(sql.Identifier(schema, "experiments")),
            (uuid.uuid4(), EXPERIMENT, HOLDOUT, json.dumps({"holdout": HOLDOUT})),
        )

        with connection.cursor() as cursor:
            first = None

            for index, values in enumerate(series):
                run = _backtest(parameters={**BASE, "seed": index})
                first = first or run
                sha = _write(tmp_path, run.run_id, values, STARTS)
                insert_run(cursor, schema, None, run)
                path = f"runs/{run.run_id}/period_returns.json"
                insert_artifacts(
                    cursor, schema, run.run_id, [StoredArtifact("period_returns", path, sha)]
                )

            insert_run(cursor, schema, None, _backtest(status="failed"))
            assert first is not None
            insert_run(cursor, schema, None, _backtest(reproduces_run_id=first.run_id))

        connection.commit()
        trials = PostgresTrials(connection, schema)
        assert trials.trial_count(EXPERIMENT) == 7  # 6 succeeded + 1 failed, not the reproduction

        outcome = validation_handler(tmp_path, tmp_path, trials)(
            {"experiment": EXPERIMENT, "method": "dsr"}
        )
        ins = [s[:-HOLDOUT] for s in series]
        assert outcome.result["metrics"]["value"] == v.deflated_sharpe(ins, 7).value

        job_id = uuid.uuid4()
        connection.execute(
            sql.SQL(
                "INSERT INTO {} (id, kind, payload, status, claimed_by, claimed_at_utc, "
                "lease_until_utc, attempts, created_at_utc) "
                "VALUES (%s, 'validation', '{{}}'::jsonb, 'running', 'w1', now(), "
                "now() + interval '5 minutes', 1, now())"
            ).format(sql.Identifier(schema, "jobs")),
            (job_id,),
        )
        connection.commit()
        PostgresJobQueue(connection, schema).complete(
            Job(job_id, "validation", {}, 1), "w1", outcome.result, outcome.run
        )

        # Recorded in its own experiment: the backtest's N is unchanged.
        assert trials.trial_count(EXPERIMENT) == 7
        assert trials.trial_count(f"validation/{EXPERIMENT}") == 1

        assert outcome.run is not None
        reproduce = reproduce_run_handler(
            tmp_path,
            RunStore(connection, schema),
            None,
            {VALIDATION: validation_reproducer(tmp_path, tmp_path, trials)},
        )
        again = reproduce({"run_id": str(outcome.run.run_id)})

    assert again.result["identical"] is True, again.result["differences"]


def test_the_backend_s_validation_payload_is_accepted_by_the_worker(tmp_path: Path) -> None:
    # The fixture the C# side asserts its payload against (ResearchJobServiceValidationTests).
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "jobs" / "validation.json").read_text(
            encoding="utf-8"
        )
    )

    outcome = validation_handler(tmp_path, tmp_path, _Store(tmp_path, _noise(24)))(payload)

    assert outcome.run is not None
    assert outcome.run.experiment == f"validation/{EXPERIMENT}"


@needs_database
def test_trials_are_read_by_trial_index_so_a_tie_goes_to_the_lowest(
    schema: str, tmp_path: Path
) -> None:
    # Trials 1 and 3 have the same returns and the best Sharpe: the winner is trial 1.
    best, other = _noise(29, trials=2)

    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute(
            sql.SQL(
                "INSERT INTO {} (id, name, created_at_utc, holdout_periods) "
                "VALUES (%s, %s, now(), %s)"
            ).format(sql.Identifier(schema, "experiments")),
            (uuid.uuid4(), EXPERIMENT, HOLDOUT),
        )

        with connection.cursor() as cursor:
            for index, values in enumerate((best, other, best)):
                run = _backtest(parameters={**BASE, "seed": index})
                sha = _write(tmp_path, run.run_id, values, STARTS)
                insert_run(cursor, schema, None, run)
                path = f"runs/{run.run_id}/period_returns.json"
                insert_artifacts(
                    cursor, schema, run.run_id, [StoredArtifact("period_returns", path, sha)]
                )

        connection.commit()
        trials = PostgresTrials(connection, schema)
        outcome = validation_handler(tmp_path, tmp_path, trials)(
            {"experiment": EXPERIMENT, "method": "oos"}
        )

    assert v.sharpe(best[:-HOLDOUT]) > v.sharpe(other[:-HOLDOUT])
    assert outcome.result["metrics"]["winner_trial_index"] == 1.0
