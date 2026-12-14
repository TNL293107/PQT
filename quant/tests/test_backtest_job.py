"""The ``backtest`` job (sprint 12 phase 2): the handler, its artifacts, and ADR-040's refusal.

Every number is invented (ADR-041). The database tests build the research
schema from ``fixtures/research_schema.sql`` in a throwaway schema, as
``test_job_queue.py`` does, and are skipped without ``PQT_TEST_DATABASE_URL``.
"""

from __future__ import annotations

import json
import math
import os
import re
import uuid
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql

from personal_quant.backtesting.artifacts import (
    KINDS,
    ArtifactIntegrityError,
    StoredArtifact,
    read_artifact,
)
from personal_quant.factors.momentum import Momentum
from personal_quant.research.experiments import (
    HoldoutNotRegisteredError,
    RunRecord,
    RunStore,
    insert_run,
    parameters_hash,
)
from personal_quant.research.protocols import FeatureEngine, History, Lookback
from personal_quant.worker.backtest import backtest_handler
from personal_quant.worker.handlers import (
    JobOutcome,
    JobRejectedError,
    TrialFailedError,
    default_handlers,
)
from personal_quant.worker.queue import Job, PostgresJobQueue
from personal_quant.worker.runner import Worker
from personal_quant.worker.validation import PostgresTrials, TrialReader
from synthetic import SyntheticBar, SyntheticDataset, weekdays, write_dataset

SESSIONS = weekdays(date(2027, 3, 1), 30)
DATASET = "c0ffee0123456789"
EXPERIMENT = f"backtest/{DATASET}/top_quantile"
HORIZON = 3
RATES = {"aaa": -0.010, "bbb": -0.004, "ccc": 0.000, "ddd": 0.004, "eee": 0.008, "fff": 0.012}
TRAILING = Momentum(formation=HORIZON, skip=0)
HOLDOUT = 3  # periods; the dataset has about 9


def _holdouts(experiment: str) -> int | None:
    return HOLDOUT if experiment == EXPERIMENT else None


class _Crashes:
    """Fails inside the job, after the payload was accepted."""

    name = "crashes"
    version = "1"
    lookback = Lookback(1)

    def compute(self, history: History) -> Mapping[str, float]:
        raise ZeroDivisionError("planted")


ENGINES: list[FeatureEngine] = [TRAILING, _Crashes()]


def _price(rate: float, index: int, later: float | None, cut: int) -> Decimal:
    # Compounded at ``rate``, then at ``later`` after session ``cut`` when given.
    if later is None or index <= cut:
        return Decimal(str(round(20_000 * (1 + rate) ** index, -1)))

    return Decimal(str(round(20_000 * (1 + rate) ** cut * (1 + later) ** (index - cut), -1)))


def _write(
    root: Path,
    later: Mapping[str, float] | None = None,
    cut: int = 0,
    rates: Mapping[str, float] = RATES,
) -> None:
    bars = [
        SyntheticBar(
            name,
            session,
            _price(rate, index, None if later is None else later[name], cut),
            volume=10_000_000,
        )
        for name, rate in rates.items()
        for index, session in enumerate(SESSIONS)
    ]
    write_dataset(
        root,
        SyntheticDataset(
            dataset_id=DATASET,
            bars=bars,
            spells={name: [(SESSIONS[0], None)] for name in rates},
            request={
                "universe": "TEST30",
                "as_of": None,
                "from": SESSIONS[TRAILING.lookback.sessions - 1].isoformat(),
                "to": SESSIONS[-1].isoformat(),
                "interval": "1d",
                "fundamentals": False,
                "rebalance_every": HORIZON,
                "features": [
                    {"name": engine.name, "version": 1, "lookback": engine.lookback.sessions}
                    for engine in ENGINES
                ],
                "label": {"horizon": HORIZON, "basis": "adjusted"},
            },
        ),
    )


def _payload(**changes: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "experiment": EXPERIMENT,
        "dataset_id": DATASET,
        "dataset_version": 1,
        "feature": TRAILING.name,
        "transform_version": "raw",
        "quantiles": 3,
        "participation": 0.1,
        "initial_capital": "100000000",
        "exclude": [],
        "buy_fee": 0.0015,
        "sell_fee": 0.0016,
        "sell_tax": 0.001,
        "spread": 0.0012,
        "slippage": 0.0007,
    }
    payload.update(changes)
    return payload


def _run(tmp_path: Path, **changes: object) -> tuple[JobOutcome, Path]:
    datasets, artifacts = tmp_path / "datasets", tmp_path / "artifacts"
    _write(datasets)
    return backtest_handler(datasets, artifacts, _holdouts, ENGINES)(_payload(**changes)), artifacts


# --- the handler ----------------------------------------------------------------


def test_a_backtest_is_one_trial_of_its_constructor_experiment(tmp_path: Path) -> None:
    outcome, _ = _run(tmp_path)

    assert outcome.run is not None
    assert (outcome.run.strategy, outcome.run.experiment) == ("backtest", EXPERIMENT)
    assert outcome.run.dataset_id == DATASET
    assert outcome.run.parameters["constructor"] == "TopQuantile"
    assert outcome.run.parameters["quantiles"] == 3
    assert outcome.run.parameters["strategy"] == f"{TRAILING.name}@1:raw"
    assert outcome.result["metrics"] == dict(outcome.run.metrics)


def test_an_excluded_name_is_never_held_and_the_rest_are_ranked_without_it(
    tmp_path: Path,
) -> None:
    # FFF has the best momentum, so the top quantile holds it unless it is excluded.
    held, root = _run(tmp_path / "a")
    without, excluded_root = _run(tmp_path / "b", exclude=["FFF", "AAA"])

    def bought(outcome: JobOutcome, at: Path) -> set[str]:
        return {
            t["instrument_id"]
            for t in read_artifact(at, outcome.artifacts[1])
            if Decimal(t["filled_quantity"]) > 0
        }

    assert "fff" in bought(held, root)
    assert not {"fff", "aaa"} & bought(without, excluded_root)
    assert bought(without, excluded_root)  # the next best are held instead
    assert without.run is not None
    assert held.run is not None
    assert without.run.parameters["exclude"] == ["AAA", "FFF"]  # sorted
    assert held.run.parameters["exclude"] == []
    assert without.run.parameters["targets_hash"] != held.run.parameters["targets_hash"]


def test_a_job_queued_before_exclude_existed_excludes_nothing(tmp_path: Path) -> None:
    datasets = tmp_path / "datasets"
    _write(datasets)
    payload = _payload()
    del payload["exclude"]

    outcome = backtest_handler(datasets, tmp_path / "artifacts", _holdouts, ENGINES)(payload)

    assert outcome.run is not None
    assert outcome.run.parameters["exclude"] == []


def test_names_are_excluded_before_the_cross_sectional_transform(tmp_path: Path) -> None:
    # wz-1 needs 5 names. Six less two leaves four: no z-scores, so nothing is held.
    # Dropped after the transform, the four would still carry scores and be bought.
    held, root = _run(tmp_path / "a", transform_version="wz-1")
    without, excluded_root = _run(tmp_path / "b", transform_version="wz-1", exclude=["AAA", "BBB"])

    def filled(outcome: JobOutcome, at: Path) -> int:
        trades = read_artifact(at, outcome.artifacts[1])
        return sum(Decimal(t["filled_quantity"]) > 0 for t in trades)

    assert filled(held, root) > 0
    assert filled(without, excluded_root) == 0


def test_a_ticker_two_instruments_share_is_refused(tmp_path: Path) -> None:
    # Tickers are labels (ADR-023 §4): aaa and aaa2 are both AAA here.
    datasets = tmp_path / "datasets"
    _write(datasets, rates={**RATES, "aaa2": 0.002})

    with pytest.raises(JobRejectedError, match="not exactly one instrument"):
        backtest_handler(datasets, tmp_path / "artifacts", _holdouts, ENGINES)(
            _payload(exclude=["AAA"])
        )


def test_a_changed_cost_is_a_new_trial_of_the_same_experiment(tmp_path: Path) -> None:
    first, _ = _run(tmp_path / "a")
    second, _ = _run(tmp_path / "b", sell_tax=0.002)

    assert first.run is not None
    assert second.run is not None
    assert first.run.experiment == second.run.experiment
    assert parameters_hash(first.run.parameters) != parameters_hash(second.run.parameters)


def test_the_same_payload_reproduces_its_equity_curve(tmp_path: Path) -> None:
    first, a = _run(tmp_path / "a")
    second, b = _run(tmp_path / "b")

    def equity(outcome: JobOutcome, root: Path) -> Any:  # noqa: ANN401 - JSON
        return read_artifact(root, next(x for x in outcome.artifacts if x.kind == "equity"))

    assert equity(first, a) == equity(second, b)


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"experiment": "backtest/c0ffee0123456789/fixed_targets"}, "trial of"),
        ({"participation": 0}, "participation"),
        ({"participation": 1.5}, "participation"),
        ({"participation": True}, "participation"),
        ({"initial_capital": 100000000}, "initial_capital"),
        ({"initial_capital": "-5"}, "initial_capital"),
        ({"initial_capital": "NaN"}, "initial_capital"),
        ({"sell_tax": 1.0}, "sell_tax"),
        ({"quantiles": 0}, "quantiles"),
        ({"feature": "not_built"}, "not built"),
        ({"surplus": 1}, "Unknown"),
        ({"exclude": "BBB"}, "list of tickers"),
        ({"exclude": [""]}, "list of tickers"),
        ({"exclude": ["BBB", "BBB"]}, "twice"),
        ({"exclude": ["ZZZ"]}, "not exactly one instrument"),
        ({"exclude": ["bbb"]}, "not exactly one instrument"),
    ],
)
def test_a_payload_the_job_cannot_use_is_refused(
    tmp_path: Path, changes: dict[str, Any], named: str
) -> None:
    with pytest.raises(JobRejectedError, match=named):
        _run(tmp_path, **changes)


def test_a_missing_field_is_refused(tmp_path: Path) -> None:
    datasets = tmp_path / "datasets"
    _write(datasets)
    payload = _payload()
    del payload["slippage"]

    with pytest.raises(JobRejectedError, match="Missing"):
        backtest_handler(datasets, tmp_path / "artifacts", _holdouts, ENGINES)(payload)


def test_without_an_artifact_root_every_backtest_is_refused(tmp_path: Path) -> None:
    datasets = tmp_path / "datasets"
    _write(datasets)

    with pytest.raises(JobRejectedError, match="PQT_ARTIFACT_ROOT"):
        backtest_handler(datasets, None, _holdouts, ENGINES)(_payload())


@pytest.mark.parametrize("holdouts", [None, lambda _: None], ids=["no_lookup", "unregistered"])
def test_a_backtest_of_an_unregistered_experiment_is_refused_before_it_runs(
    tmp_path: Path, holdouts: Callable[[str], int | None] | None
) -> None:
    datasets, artifacts = tmp_path / "datasets", tmp_path / "artifacts"
    _write(datasets)

    with pytest.raises(JobRejectedError, match="holdout_periods"):
        backtest_handler(datasets, artifacts, holdouts, ENGINES)(_payload())

    assert not artifacts.exists()


def test_the_surfaced_metrics_cover_the_in_sample_periods_only(tmp_path: Path) -> None:
    # ADR-040: only the OOS job reads the holdout. The same dataset with every
    # name's rate reversed after the holdout starts records the same metrics,
    # while the artifacts, which keep the full series, differ.
    first, root = _run(tmp_path / "a")
    periods = read_artifact(root, first.artifacts[2])
    cut = SESSIONS.index(date.fromisoformat(periods[-HOLDOUT]["start"]))

    datasets, artifacts = tmp_path / "b" / "datasets", tmp_path / "b" / "artifacts"
    reversed_rates = dict(zip(RATES, reversed(RATES.values()), strict=True))
    _write(datasets, later=reversed_rates, cut=cut)
    second = backtest_handler(datasets, artifacts, _holdouts, ENGINES)(_payload())

    assert first.run is not None
    assert second.run is not None
    assert first.run.metrics == second.run.metrics
    assert first.result["metrics"] == dict(first.run.metrics)
    assert first.run.metrics["periods"] == len(periods) - HOLDOUT
    assert read_artifact(artifacts, second.artifacts[2]) != periods


def test_the_in_sample_metrics_compound_the_in_sample_period_returns(tmp_path: Path) -> None:
    outcome, root = _run(tmp_path)
    assert outcome.run is not None
    periods = read_artifact(root, outcome.artifacts[2])
    growth = math.prod(1 + p["value"] for p in periods[:-HOLDOUT])
    total_return, final_equity = (
        outcome.run.metrics["total_return"],
        outcome.run.metrics["final_equity"],
    )
    assert total_return is not None

    assert growth != 1
    assert total_return == pytest.approx(growth - 1, rel=1e-12)
    assert final_equity == pytest.approx(100_000_000 * growth, rel=1e-12)
    assert final_equity == pytest.approx(100_000_000 * (1 + total_return), rel=1e-12)


def test_a_fill_at_the_holdout_s_first_open_is_not_an_in_sample_trade(tmp_path: Path) -> None:
    # Rates reversed after session 12: the top quantile changes, and fills land
    # both before the holdout and exactly on its first session (the period's
    # start), which belongs to the holdout.
    datasets, artifacts = tmp_path / "datasets", tmp_path / "artifacts"
    _write(datasets, later=dict(zip(RATES, reversed(RATES.values()), strict=True)), cut=12)
    outcome = backtest_handler(datasets, artifacts, _holdouts, ENGINES)(_payload())
    assert outcome.run is not None
    start = read_artifact(artifacts, outcome.artifacts[2])[-HOLDOUT]["start"]
    filled = [
        t["session"]
        for t in read_artifact(artifacts, outcome.artifacts[1])
        if Decimal(t["filled_quantity"]) > 0
    ]

    assert start in filled
    assert any(session < start for session in filled)
    assert outcome.run.metrics["trades"] == sum(session < start for session in filled)


@pytest.mark.parametrize("holdout", [8, 9], ids=["equal", "longer"])
def test_a_backtest_with_no_period_before_its_holdout_is_rejected(
    tmp_path: Path, holdout: int
) -> None:
    # The dataset gives 8 periods: a holdout of 8 or more leaves no in-sample.
    datasets, artifacts = tmp_path / "datasets", tmp_path / "artifacts"
    _write(datasets)

    with pytest.raises(JobRejectedError, match="no in-sample period"):
        backtest_handler(datasets, artifacts, lambda _: holdout, ENGINES)(_payload())

    assert not artifacts.exists()


def test_the_worker_reads_holdouts_through_its_run_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without this wiring every production backtest would be refused.
    from personal_quant.worker import __main__ as entry

    class _Connection:
        def __enter__(self) -> _Connection:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    class _Wired(Exception):  # noqa: N818 - a sentinel, not an error
        pass

    wired: list[Any] = []

    def capture(
        root: Path,
        runs: RunStore,
        artifacts: Path | None,
        holdouts: Callable[[str], int | None] | None,
        trials: TrialReader | None,
    ) -> None:
        wired.append((runs, holdouts, trials))
        raise _Wired

    monkeypatch.setenv("RESEARCH_DB_PASSWORD", "invented")
    monkeypatch.setenv("PQT_DATASET_ROOT", str(tmp_path))
    monkeypatch.setattr("signal.signal", lambda *args: None)
    monkeypatch.setattr("psycopg.connect", lambda **kwargs: _Connection())
    monkeypatch.setattr(entry, "default_handlers", capture)

    with pytest.raises(_Wired):
        entry.main()

    [(runs, holdouts, trials)] = wired
    assert holdouts == runs.holdout_periods
    assert isinstance(trials, PostgresTrials)  # without it every validation is refused


class _Queue:
    """Hands out one job; its store refuses every run, as insert_run does unregistered."""

    def __init__(self, job: Job) -> None:
        self.pending = [job]
        self.failed: dict[str, str] = {}

    def claim(self, worker: str, lease: Any) -> Job | None:  # noqa: ANN401
        return self.pending.pop() if self.pending else None

    def complete(self, job: Job, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        raise HoldoutNotRegisteredError("Experiment x must exist with holdout_periods set.")

    def fail(self, job: Job, worker: str, error: str, run: RunRecord | None = None) -> None:
        if run is not None:
            raise HoldoutNotRegisteredError("Experiment x must exist with holdout_periods set.")

        self.failed[job.kind] = error


@pytest.mark.parametrize("kind", ["completes", "fails_as_a_trial"])
def test_a_refusal_at_record_time_fails_the_job_and_not_the_worker(kind: str) -> None:
    # Were it to escape run_once, the worker would exit, restart, and run the
    # job again until 'Abandoned after 3 attempts' hid the reason.
    def completes(payload: Mapping[str, Any]) -> JobOutcome:
        return JobOutcome({})

    def fails_as_a_trial(payload: Mapping[str, Any]) -> JobOutcome:
        raise TrialFailedError(ZeroDivisionError("planted"), _backtest_run())

    queue = _Queue(Job(uuid.uuid4(), "backtest", {}, 1))
    handler = completes if kind == "completes" else fails_as_a_trial

    assert Worker(queue, {"backtest": handler}, "w1").run_once() is True
    assert "holdout_periods" in queue.failed["backtest"]


def test_the_worker_fails_a_backtest_of_an_unregistered_experiment_with_the_reason(
    tmp_path: Path,
) -> None:
    datasets = tmp_path / "datasets"
    _write(datasets)
    queue = _Queue(Job(uuid.uuid4(), "backtest", _payload(), 1))
    handler = backtest_handler(datasets, tmp_path / "artifacts", lambda _: None, ENGINES)

    assert Worker(queue, {"backtest": handler}, "w1").run_once() is True
    assert queue.failed["backtest"].startswith("Rejected: Experiment 'backtest/")


def test_a_job_that_fails_after_its_payload_is_accepted_is_a_failed_trial(tmp_path: Path) -> None:
    with pytest.raises(TrialFailedError, match="planted") as failure:
        _run(tmp_path, feature="crashes")

    run = failure.value.run
    assert (run.status, run.strategy, run.experiment) == ("failed", "backtest", EXPERIMENT)
    assert run.reproduces_run_id is None


def test_the_worker_runs_backtests_by_kind(tmp_path: Path) -> None:
    class _NoRuns:
        def load(self, run_id: uuid.UUID) -> None:
            return None

    assert "backtest" in default_handlers(tmp_path, _NoRuns(), tmp_path / "artifacts")


# --- the artifacts ----------------------------------------------------------------


def test_the_three_artifacts_are_written_under_the_run_and_hash_to_their_rows(
    tmp_path: Path,
) -> None:
    outcome, root = _run(tmp_path)
    assert outcome.run is not None

    assert [a.kind for a in outcome.artifacts] == list(KINDS)

    for artifact in outcome.artifacts:
        assert artifact.path == f"runs/{outcome.run.run_id}/{artifact.kind}.json"
        assert read_artifact(root, artifact) is not None

    periods = read_artifact(root, outcome.artifacts[2])
    assert periods
    assert set(periods[0]) == {"start", "end", "value"}
    trades = read_artifact(root, outcome.artifacts[1])
    assert trades
    assert {"session", "side", "target_quantity", "filled_quantity", "price", "reason"} <= set(
        trades[0]
    )


def test_no_temporary_file_is_left_behind(tmp_path: Path) -> None:
    _, root = _run(tmp_path)

    assert not [p for p in root.rglob("*") if p.name.endswith(".tmp")]


def test_a_tampered_artifact_is_refused_on_read(tmp_path: Path) -> None:
    outcome, root = _run(tmp_path)
    equity = outcome.artifacts[0]
    path = root / equity.path
    path.write_bytes(path.read_bytes().replace(b'"equity"', b'"equitY"', 1))

    with pytest.raises(ArtifactIntegrityError, match="hashes to"):
        read_artifact(root, equity)


@pytest.mark.parametrize("path", ["../outside.json", "/etc/passwd", "runs/../../x.json"])
def test_a_path_outside_the_root_is_refused(tmp_path: Path, path: str) -> None:
    with pytest.raises(ArtifactIntegrityError, match="outside"):
        read_artifact(tmp_path, StoredArtifact("equity", path, "0" * 64))


def test_a_missing_artifact_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ArtifactIntegrityError, match="missing"):
        read_artifact(tmp_path, StoredArtifact("equity", "runs/x/equity.json", "0" * 64))


# --- against PostgreSQL: ADR-040 and the artifact rows ----------------------------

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


def _experiment(connection: psycopg.Connection[Any], schema: str, holdout: int | None) -> None:
    connection.execute(
        sql.SQL(
            "INSERT INTO {} (id, name, created_at_utc, holdout_periods, pre_registered_params) "
            "VALUES (%s, %s, now(), %s, %s)"
        ).format(sql.Identifier(schema, "experiments")),
        (
            uuid.uuid4(),
            EXPERIMENT,
            holdout,
            None if holdout is None else json.dumps({"holdout": holdout}),
        ),
    )
    connection.commit()


def _backtest_run() -> RunRecord:
    now = datetime.now(UTC)
    return RunRecord(
        experiment=EXPERIMENT,
        strategy="backtest",
        universe_code="TEST30",
        universe_as_of=None,
        membership="point_in_time",
        dataset_id=DATASET,
        dataset_version=1,
        schema_version=5,
        content_hash="a" * 64,
        factor_version="momentum@1:raw",
        parameters={"constructor": "TopQuantile"},
        metrics={"final_equity": 1.0},
        started_at=now,
        finished_at=now,
    )


@needs_database
@pytest.mark.parametrize("holdout", [None, "absent"], ids=["no_holdout", "no_experiment"])
def test_a_backtest_run_is_refused_without_a_pre_registered_experiment(
    schema: str, holdout: str | None
) -> None:
    with psycopg.connect(DATABASE_URL) as connection:
        if holdout is None:
            _experiment(connection, schema, None)

        with (
            pytest.raises(HoldoutNotRegisteredError, match="holdout_periods"),
            connection.transaction(),
            connection.cursor() as cursor,
        ):
            insert_run(cursor, schema, None, _backtest_run())

        # Never auto-created: the refusal left no experiment behind.
        count = connection.execute(
            sql.SQL("SELECT count(*) FROM {} WHERE name = %s").format(
                sql.Identifier(schema, "experiments")
            ),
            (EXPERIMENT,),
        ).fetchone()
        assert count == (0 if holdout == "absent" else 1,)


@needs_database
def test_the_worker_reads_the_holdout_it_checks_from_u9(schema: str) -> None:
    with psycopg.connect(DATABASE_URL) as connection:
        _experiment(connection, schema, 8)
        store = RunStore(connection, schema)

        assert store.holdout_periods(EXPERIMENT) == 8
        assert store.holdout_periods("backtest/c0ffee0123456789/fixed_targets") is None


@needs_database
def test_a_completed_backtest_job_records_its_run_and_artifact_rows_together(
    schema: str, tmp_path: Path
) -> None:
    outcome, _ = _run(tmp_path)
    assert outcome.run is not None
    job_id = uuid.uuid4()

    with psycopg.connect(DATABASE_URL) as connection:
        _experiment(connection, schema, 8)
        connection.execute(
            sql.SQL(
                "INSERT INTO {} (id, kind, payload, status, claimed_by, claimed_at_utc, "
                "lease_until_utc, attempts, created_at_utc) VALUES (%s, 'backtest', '{{}}'::jsonb, "
                "'running', 'w1', now(), now() + interval '5 minutes', 1, now())"
            ).format(sql.Identifier(schema, "jobs")),
            (job_id,),
        )
        connection.commit()

        PostgresJobQueue(connection, schema).complete(
            Job(job_id, "backtest", {}, 1), "w1", outcome.result, outcome.run, outcome.artifacts
        )

        rows = connection.execute(
            sql.SQL("SELECT kind, path, sha256 FROM {} WHERE run_id = %s ORDER BY kind").format(
                sql.Identifier(schema, "run_artifacts")
            ),
            (outcome.run.run_id,),
        ).fetchall()

    assert rows == sorted((a.kind, a.path, a.sha256) for a in outcome.artifacts)


def test_the_backend_s_backtest_payload_is_accepted_by_the_worker(tmp_path: Path) -> None:
    # The fixture the C# side asserts its payload against (ResearchJobServiceBacktestTests).
    payload: dict[str, Any] = json.loads(
        (Path(__file__).parent / "fixtures" / "jobs" / "backtest.json").read_text(encoding="utf-8")
    )
    assert payload["dataset_id"] == DATASET
    datasets = tmp_path / "datasets"
    _write(datasets)

    outcome = backtest_handler(datasets, tmp_path / "artifacts", _holdouts, ENGINES)(payload)

    assert outcome.run is not None
    assert (outcome.run.strategy, outcome.run.experiment) == ("backtest", EXPERIMENT)
