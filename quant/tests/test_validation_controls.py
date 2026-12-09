"""Sprint 13 controls and hand values for research validation (ADR-040), written by QA + QC.

Every test is ``xfail(strict=True, raises=ImportError)`` until Dev's module
lands. Each fails today only because ``personal_quant.validation`` does not
exist, and a strict xfail turns red the moment one passes, so Dev removes the
marker as each method is built. Every number is invented or drawn from a seeded
``random.Random`` (ADR-041). The tests use the standard library only.

Proposed minimal interface, in ``personal_quant.validation``. Change the names
only by agreement with QA + QC, so these stay the oracle.

``trials`` is a sequence of per-period return series, all the same length, in
``trial_index`` order. Position 0 is the lowest index, which wins ties
(ADR-040). Each method sees only the window it is handed: the job passes the
in-sample window to every method except OOS, which gets the full window.

Functions:

* ``sharpe(returns) -> float``: the per-period mean over the sample standard
  deviation (ddof = 1). It is 0 for a zero-variance series.
* ``out_of_sample(trials, holdout=8) -> OutOfSample``. Fields: ``winner``
  (position), ``in_sample_mean``, ``in_sample_sharpe``, ``oos_mean``,
  ``oos_sharpe``, ``absent``.
* ``walk_forward(trials, train=8, test=2) -> WalkForward``. Fields: ``mean``,
  ``sharpe``, ``folds``, ``absent``.
* ``perturbation(winner, perturbed) -> Perturbation``. Fields: ``minimum``,
  ``median``, ``maximum`` (Sharpe), and ``collapses``, meaning the median is
  at most half the winner's Sharpe.
* ``regime_labels(index, starts, lookback=60) -> list[str | None]``: ``"up"``
  or ``"down"`` for each period start (a position in ``index``). It is
  ``None`` where fewer than ``lookback`` sessions of history exist.
* ``regime_split(returns, labels) -> dict[str, Regime]``. Fields: ``mean``,
  ``sharpe``, ``periods``, ``absent``. Periods labelled ``None`` are left out.
* ``deflated_sharpe(trials, trial_count) -> Outcome``: the in-sample winner's
  DSR. ``trial_count`` is N, which the job reads with ``trial_count`` below
  and never takes from its caller.
* ``pbo(trials, partitions=4) -> Outcome``.
* ``trial_count(connection, experiment, schema="research") -> int``: N, the
  non-reproduction runs of the experiment, failed included.

Types:

* ``Outcome``: fields ``value`` (``float | None``), ``sample`` (T for DSR,
  the combination count for PBO) and ``absent`` (``None`` or the reason).

Every result is a frozen dataclass. A method below its floor returns its
statistic as ``None``, with ``absent`` set to a non-empty reason.

Phase 2 (Dev) adds ``research.experiments.holdout_periods``. A backtest run
(strategy ``backtest``) whose experiment does not exist, or exists without
``holdout_periods``, is refused by ``insert_run`` with
``personal_quant.research.experiments.HoldoutNotRegisteredError``. The
database tests are skipped without ``PQT_TEST_DATABASE_URL``, as the job
queue's are.
"""

from __future__ import annotations

import importlib
import math
import os
import random
import re
import statistics
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from statistics import NormalDist
from typing import Any

import pytest

pytestmark = pytest.mark.xfail(
    strict=True,
    reason="sprint 13 research validation not built yet (ADR-040)",
    raises=ImportError,
)

K = 200  # fixed seeds 0..199: a single seed passes or fails by luck (ADR-040)
N = 20
T = 16  # the in-sample window every method but OOS runs on
HOLDOUT = 8
SIGMA = 0.05  # invented per-period volatility; every Sharpe is scale-free
GAMMA = 0.5772156649015329  # Euler-Mascheroni

DATABASE_URL = os.environ.get("PQT_TEST_DATABASE_URL", "")
FIXTURE = Path(__file__).parent / "fixtures" / "research_schema.sql"


def _v() -> Any:  # noqa: ANN401 - the module is not built yet
    # By name, so mypy passes before Dev's module lands; ImportError until then.
    return importlib.import_module("personal_quant.validation")


def _rng(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 - seeded test draws, not a secret.


def _noise(rng: random.Random, trials: int, periods: int) -> list[list[float]]:
    return [[rng.gauss(0.0, SIGMA) for _ in range(periods)] for _ in range(trials)]


def _genuine(rng: random.Random, periods: int) -> list[list[float]]:
    # N - 1 noise trials, then one with a persistent mean at SNR 2.0, placed
    # last so it never wins a tie by position.
    edge = [rng.gauss(2.0 * SIGMA, SIGMA) for _ in range(periods)]
    return [*_noise(rng, N - 1, periods), edge]


def _in_sample(trials: Sequence[Sequence[float]]) -> list[list[float]]:
    return [list(t[:T]) for t in trials]


# --- Shared definitions ----------------------------------------------------------


def test_sharpe_is_per_period_with_ddof_1_and_zero_without_variance() -> None:
    v = _v()

    # [0.02, 0.00] x 3: mean 0.01; the ddof=1 variance is 6 x 0.0001 / 5.
    assert v.sharpe([0.02, 0.0] * 3) == pytest.approx(0.01 / math.sqrt(0.0006 / 5), rel=1e-12)
    assert v.sharpe([0.01] * 6) == 0.0


# --- Hand values -----------------------------------------------------------------

# 8 periods x 4 trials, S = 4: blocks B0 = rows 0-1, B1 = 2-3, B2 = 4-5, B3 = 6-7.
CSCV = [
    [0.02, 0.00, 0.02, 0.00, 0.02, 0.00, 0.02, 0.00],  # t0: Sharpe 0.866 on every half
    [0.04, 0.02, 0.04, 0.02, 0.00, -0.02, 0.00, -0.02],  # t1: strong early, weak late
    [0.00, -0.02, 0.00, -0.02, 0.04, 0.02, 0.04, 0.02],  # t2: the mirror of t1
    [0.01, -0.01, 0.01, -0.01, 0.01, -0.01, 0.01, -0.01],  # t3: Sharpe 0 everywhere
]


def test_cscv_on_8_by_4_with_s_4_matches_the_six_combinations_by_hand() -> None:
    # Sharpe on two blocks (4 rows). t0 is 0.866 on any half and t3 is 0.
    # t1 on {B0,B1} is 0.03/0.011547 = 2.598, on {B2,B3} -0.866, and on a
    # mixed half 0.01/0.025820 = 0.387; t2 mirrors it.
    #   J = {B0,B1}: IS winner t1; OOS {B2,B3}: t1 -0.866 ranks 1 of 4; w = 1/5, overfit
    #   J = {B0,B2}, {B0,B3}, {B1,B2}, {B1,B3}: winner t0 (0.866 beats 0.387);
    #       OOS is mixed too: t0 ranks 4; w = 4/5, not overfit
    #   J = {B2,B3}: IS winner t2; OOS {B0,B1}: t2 -0.866 ranks 1; w = 1/5, overfit
    # PBO = 2 / 6.
    result = _v().pbo(CSCV, partitions=4)

    assert result.value == pytest.approx(2 / 6, abs=1e-12)
    assert result.sample == 6
    assert result.absent is None


def test_cscv_drops_the_earliest_rows_when_t_is_not_a_multiple_of_s() -> None:
    # Two invented rows are put in front. They must be dropped, leaving the
    # hand case and PBO 2/6. Dropping the two latest rows instead gives 4/6.
    padded = [[0.09, 0.09, *t] for t in CSCV]
    padded[3][:2] = [0.50, 0.50]

    assert _v().pbo(padded, partitions=4).value == pytest.approx(2 / 6, abs=1e-12)


def test_cscv_ranks_ties_by_average_and_counts_w_one_half_as_overfit() -> None:
    # The padded matrix of the test above, but cut at the front instead: its
    # last two rows are dropped, so the invented front rows stay in block B0.
    #   J = {B0,B1}, {B0,B2}: t1 and t2 tie out of sample; the winner's average
    #       rank is 2.5, so w = 2.5 / 5 = 0.5, which counts as overfit.
    #   J = {B0,B3}, {B1,B2}: w = 1/5, overfit.
    #   J = {B1,B3}, {B2,B3}: w = 3/5, not overfit.
    # PBO = 4/6. Ranking a tie at its highest rank (w = 3/5) or "w < 0.5" changes it.
    padded = [[0.09, 0.09, *t] for t in CSCV]
    padded[3][:2] = [0.50, 0.50]

    result = _v().pbo([t[:-2] for t in padded], partitions=4)

    assert result.value == pytest.approx(4 / 6, abs=1e-12)


def test_a_three_way_tie_out_of_sample_takes_the_average_rank() -> None:
    # t0 three times and t3: t0 is 0.866 on any half and t3 is 0. The winner is
    # position 0 (a tie in-sample) and ties two others at the top out of sample:
    # ranks 2, 3 and 4 average 3, so w = 3/5 on all 6 combinations: PBO 0.
    # Ranking a tie at its lowest rank (w = 2/5) would give PBO 1.
    result = _v().pbo([CSCV[0], CSCV[0], CSCV[0], CSCV[3]], partitions=4)

    assert result.value == 0.0


def test_an_in_sample_tie_goes_to_the_lowest_trial_index() -> None:
    # Positions 0 and 1 are identical in-sample (Sharpe 0.866) and differ only
    # in the holdout; position 2 is weaker. The winner must be position 0.
    trials = [
        [0.02, 0.00] * 3 + [0.01] * 6,
        [0.02, 0.00] * 3 + [-0.01] * 6,
        [0.01, -0.01] * 3 + [0.00] * 6,
    ]

    result = _v().out_of_sample(trials, holdout=6)

    assert result.winner == 0
    assert result.oos_mean == pytest.approx(0.01, abs=1e-12)


def test_dsr_on_a_small_case_matches_the_published_formula() -> None:
    # The winner is [0.02, 0.00] x 6 (T = 12), the other [0.01, -0.01] x 6.
    # SR = 0.01 / sqrt(12 x 0.0001 / 11) = sqrt(11/12); the other's SR = 0.
    # V = var([sqrt(11/12), 0], ddof = 1) = 11/24.
    # The winner's returns are two-point symmetric: gamma3 = 0, and gamma4 = 1
    # (population, non-excess), so the denominator is sqrt(1 - 0 + 0) = 1.
    # N = 3:
    #   SR0 = sqrt(11/24) x ((1 - g) Phi^-1(1 - 1/3) + g Phi^-1(1 - 1/(3e)))
    #   DSR = Phi((SR - SR0) x sqrt(11)).
    z = NormalDist()
    sr = math.sqrt(11 / 12)
    sr0 = math.sqrt(11 / 24) * (
        (1 - GAMMA) * z.inv_cdf(1 - 1 / 3) + GAMMA * z.inv_cdf(1 - 1 / (3 * math.e))
    )
    expected = z.cdf((sr - sr0) * math.sqrt(11))

    result = _v().deflated_sharpe([[0.02, 0.0] * 6, [0.01, -0.01] * 6], trial_count=3)

    assert result.value == pytest.approx(expected, abs=1e-12)
    assert result.value == pytest.approx(0.89627, abs=1e-5)
    assert result.sample == 12


def test_dsr_rises_when_n_falls_with_the_same_trials() -> None:
    # N = 2 drops the Phi^-1(1 - 1/N) term to 0: SR0 is smaller, so DSR is higher.
    trials = [[0.02, 0.0] * 6, [0.01, -0.01] * 6]

    assert _v().deflated_sharpe(trials, trial_count=2).value == pytest.approx(0.97770, abs=1e-5)


# --- Floors: absent with a reason, never a number from too few periods ------------


def test_each_method_below_its_floor_is_absent_with_a_reason() -> None:
    v = _v()
    rng = _rng(7)
    short = _noise(rng, 4, 11)  # T = 11 < 12 for DSR

    def absent(result: Any) -> bool:  # noqa: ANN401 - the module is not built yet
        return isinstance(result.absent, str) and result.absent != ""

    dsr_short = v.deflated_sharpe(short, trial_count=4)
    assert dsr_short.value is None
    assert absent(dsr_short)
    assert absent(v.deflated_sharpe(_noise(rng, 1, 16), trial_count=1))  # N < 2

    pbo_short = v.pbo(_noise(rng, 4, 7), partitions=4)  # T < 2S
    assert pbo_short.value is None
    assert absent(pbo_short)
    assert absent(v.pbo(_noise(rng, 1, 16), partitions=4))  # N_s < 2

    oos = v.out_of_sample(_noise(rng, 4, 13), holdout=8)  # 5 in-sample periods < 6
    assert oos.oos_mean is None
    assert absent(oos)
    assert absent(v.out_of_sample(_noise(rng, 4, 16), holdout=5))  # holdout < 6

    wf = v.walk_forward(_noise(rng, 4, 13), train=8, test=2)  # (13 - 8) // 2 = 2 folds < 3
    assert wf.mean is None
    assert absent(wf)

    split = v.regime_split([0.01] * 9, ["up"] * 6 + ["down"] * 3)
    assert split["up"].periods == 6
    assert split["up"].absent is None
    assert split["down"].mean is None
    assert absent(split["down"])


def test_walk_forward_selects_on_a_rolling_window_not_an_anchored_one() -> None:
    # Two trials over 16 periods, train 8, test 2: 4 folds testing rows 8..15.
    # A is far ahead in rows 0-1 only; afterwards B beats it on every window.
    #   fold 0, train rows 0-7: A wins (its rows 0-1); it is tested on rows 8-9.
    #   folds 1-3, train rows 2-9, 4-11, 6-13: A's lead has rolled out, so B
    #     wins (mean 0.02 against 0.01, same spread) and is tested on rows 10-15.
    # Concatenated: [0.02, 0.00] + [0.03, 0.01] x 3, mean 0.14 / 8 = 0.0175.
    # An anchored window keeps rows 0-1 and picks A every fold: mean 0.01.
    a = [0.30, 0.30] + [0.02, 0.00] * 7
    b = [-0.30, -0.30] + [0.03, 0.01] * 7

    result = _v().walk_forward([a, b], train=8, test=2)

    assert result.folds == 4
    assert result.mean == pytest.approx(0.0175, abs=1e-12)


def test_the_default_split_gives_4_walk_forward_folds_and_6_combinations() -> None:
    # ADR-040 defaults on 16 in-sample periods: (16 - 8) / 2 = 4 folds; C(4,2) = 6.
    v = _v()
    trials = _noise(_rng(11), 4, T)

    assert v.walk_forward(trials, train=8, test=2).folds == 4
    assert v.pbo(trials, partitions=4).sample == 6


# --- Regimes: ex ante, point in time ----------------------------------------------


def test_a_regime_is_read_at_the_period_start_and_never_from_later_sessions() -> None:
    v = _v()
    # An invented cumulated index of 70 sessions: flat at 100 for 60, then up.
    index = [100.0] * 60 + [100.0 + i for i in range(1, 11)]
    starts = [10, 59, 62, 69]

    labels = v.regime_labels(index, starts, lookback=60)

    # Session 10 has 11 sessions of history < 60: absent. 59 has exactly 60
    # and sits at its mean (not above): down. 62 and 69 are above: up.
    assert labels == [None, "down", "up", "up"]

    # Changing everything after session 62 must not change its label.
    # Huge, so a peek at any later session raises the mean and flips it to down.
    later = index[:63] + [1e9] * 7
    assert v.regime_labels(later, [62], lookback=60) == ["up"]


# --- Controls over K = 200 fixed seeds (ADR-040 "Controls first") -----------------


def test_pure_noise_is_flagged_by_every_method() -> None:
    v = _v()
    pbos: list[float] = []
    dsr_high = 0
    oos_means: list[float] = []
    wf_means: list[float] = []
    collapsed = 0

    for seed in range(K):
        rng = _rng(seed)
        full = _noise(rng, N, T + HOLDOUT)
        trials = _in_sample(full)
        pbos.append(v.pbo(trials, partitions=4).value)
        dsr_high += v.deflated_sharpe(trials, trial_count=N).value >= 0.95
        oos_means.append(v.out_of_sample(full, holdout=HOLDOUT).oos_mean)
        wf_means.append(v.walk_forward(trials, train=8, test=2).mean)
        winner = trials[max(range(N), key=lambda i: (v.sharpe(trials[i]), -i))]
        collapsed += v.perturbation(winner, _noise(rng, 8, T)).collapses

    def within_two_se(values: list[float]) -> bool:
        return abs(statistics.mean(values)) <= 2 * statistics.stdev(values) / math.sqrt(K)

    assert 0.45 <= statistics.mean(pbos) <= 0.55
    assert dsr_high / K <= 0.05
    assert within_two_se(oos_means)
    assert within_two_se(wf_means)
    # shortcut: ADR-040 says only "the edge collapses"; 90% of seeds is QA's bar.
    assert collapsed / K >= 0.90


def test_a_memorised_library_has_pbo_at_least_0_9() -> None:
    # Each series is demeaned over the in-sample window PBO runs on, so the
    # in-sample winner is the out-of-sample loser. Single seed (ADR-040).
    trials = _noise(_rng(2027), N, T)
    memorised = [[x - statistics.mean(t) for x in t] for t in trials]

    assert _v().pbo(memorised, partitions=4).value >= 0.9


def test_a_genuine_edge_is_not_flagged() -> None:
    v = _v()
    dsr_high = 0
    pbo_low = 0

    for seed in range(K):
        full = _genuine(_rng(seed), T + HOLDOUT)
        trials = _in_sample(full)
        dsr_high += v.deflated_sharpe(trials, trial_count=N).value >= 0.95
        pbo_low += v.pbo(trials, partitions=4).value <= 0.1
        oos = v.out_of_sample(full, holdout=HOLDOUT)
        assert oos.oos_mean > 0, f"seed {seed}"

    assert dsr_high / K >= 0.90
    assert pbo_low / K >= 0.85


# --- Reproducible ------------------------------------------------------------------


def test_every_method_gives_an_identical_result_on_the_same_input() -> None:
    v = _v()
    full = _noise(_rng(42), N, T + HOLDOUT)
    trials = _in_sample(full)

    def once() -> tuple[Any, ...]:
        return (
            v.out_of_sample(full, holdout=HOLDOUT),
            v.walk_forward(trials, train=8, test=2),
            v.deflated_sharpe(trials, trial_count=N),
            v.pbo(trials, partitions=4),
            v.perturbation(trials[0], trials[1:]),
            v.regime_split(trials[0], ["up", "down"] * 8),
        )

    assert once() == once()


# --- U9: N is read, not passed; the holdout is registered first --------------------


@pytest.fixture
def schema() -> Iterator[str]:
    """Create a throwaway copy of the research schema and drop it afterwards."""
    if not DATABASE_URL:
        pytest.skip("Set PQT_TEST_DATABASE_URL to a PostgreSQL database to test U9 reads.")

    import psycopg
    from psycopg import sql

    name = f"research_test_{uuid.uuid4().hex[:12]}"
    ddl = re.sub(r"\bresearch(?=[.;])", name, FIXTURE.read_text(encoding="utf-8"))

    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(ddl)

    yield name

    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


def _refusal() -> type[Exception]:
    # By name, so mypy passes before phase 2 lands; a missing name is the xfail's ImportError.
    experiments = importlib.import_module("personal_quant.research.experiments")

    try:
        refusal: type[Exception] = experiments.HoldoutNotRegisteredError
    except AttributeError as missing:
        raise ImportError("HoldoutNotRegisteredError is not built yet (phase 2)") from missing

    return refusal


def _record(experiment: str, **changes: Any) -> Any:  # noqa: ANN401
    from personal_quant.research.experiments import RunRecord

    record = RunRecord(
        experiment=experiment,
        strategy="backtest",
        universe_code="TEST30",
        universe_as_of=None,
        membership="point_in_time",
        dataset_id="b0a1c2d3e4f50617",
        dataset_version=1,
        schema_version=3,
        content_hash="c" * 64,
        factor_version="momentum_12_1@1",
        parameters={"initial_capital": "10000000"},
        metrics={"sharpe": 0.1},
        started_at=datetime(2027, 1, 4, 1, 0, tzinfo=UTC),
        finished_at=datetime(2027, 1, 4, 1, 1, tzinfo=UTC),
    )
    return replace(record, **changes)


def _register(connection: Any, schema: str, experiment: str, holdout: int | None) -> None:  # noqa: ANN401
    from psycopg import sql

    connection.execute(
        sql.SQL(
            "INSERT INTO {} (id, name, created_at_utc, holdout_periods) VALUES (%s, %s, now(), %s)"
        ).format(sql.Identifier(schema, "experiments")),
        (uuid.uuid4(), experiment, holdout),
    )


def test_n_is_read_from_u9_with_failed_trials_and_without_reproductions(schema: str) -> None:
    v = _v()
    import psycopg

    from personal_quant.research.experiments import insert_run

    experiment = "backtest/b0a1c2d3e4f50617/top_quantile"

    with psycopg.connect(DATABASE_URL) as connection:
        _register(connection, schema, experiment, HOLDOUT)
        cursor = connection.cursor()
        first = _record(experiment)
        insert_run(cursor, schema, None, first)
        insert_run(cursor, schema, None, _record(experiment, status="failed"))
        insert_run(cursor, schema, None, _record(experiment))
        connection.commit()

        assert v.trial_count(connection, experiment, schema=schema) == 3

        insert_run(cursor, schema, None, _record(experiment, reproduces_run_id=first.run_id))
        connection.commit()

        assert v.trial_count(connection, experiment, schema=schema) == 3


@pytest.mark.parametrize("holdout", [None, "missing"], ids=["no_holdout", "no_experiment"])
def test_a_backtest_run_is_refused_unless_its_experiment_registered_a_holdout(
    schema: str, holdout: str | None
) -> None:
    import psycopg

    from personal_quant.research.experiments import insert_run

    refused = _refusal()

    experiment = "backtest/b0a1c2d3e4f50617/top_quantile"

    with psycopg.connect(DATABASE_URL) as connection:
        if holdout is None:
            _register(connection, schema, experiment, None)

        with pytest.raises(refused):
            insert_run(connection.cursor(), schema, None, _record(experiment))


def test_a_backtest_run_is_recorded_when_its_holdout_is_registered(schema: str) -> None:
    import psycopg

    from personal_quant.research.experiments import insert_run

    _refusal()
    experiment = "backtest/b0a1c2d3e4f50617/top_quantile"

    with psycopg.connect(DATABASE_URL) as connection:
        _register(connection, schema, experiment, HOLDOUT)

        assert insert_run(connection.cursor(), schema, None, _record(experiment)) == 1
