"""Research validation (ADR-040): how far a backtest's winner can be trusted.

Each function takes per-period return series, one per trial, all the same
length and in ``trial_index`` order: position 0 is the lowest index and wins
ties. Each method sees only the window it is handed; the job passes the
in-sample window to every method except :func:`out_of_sample`.

A method below its floor returns its statistic as ``None`` with ``absent`` set
to the reason, never a number from too few periods.
"""

from __future__ import annotations

import itertools
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from statistics import NormalDist
from typing import Any

import psycopg
from psycopg import sql

from personal_quant.research.protocols import Bar, Dataset

__all__ = [
    "OutOfSample",
    "Outcome",
    "Perturbation",
    "Regime",
    "WalkForward",
    "best_trial",
    "deflated_sharpe",
    "member_mean_index",
    "out_of_sample",
    "pbo",
    "perturbation",
    "regime_labels",
    "regime_split",
    "sharpe",
    "trial_count",
    "walk_forward",
]

_EULER_GAMMA = 0.5772156649015329
_MINIMUM_SIDE = 6  # OOS: periods on each side of the holdout
_MINIMUM_FOLDS = 3  # walk-forward
_MINIMUM_REGIME = 6  # periods per regime
_MINIMUM_DSR_PERIODS = 12
_REGIMES = ("up", "down")

Series = Sequence[float]


@dataclass(frozen=True, slots=True)
class Outcome:
    """A statistic with its effective sample: T for DSR, the combination count for PBO."""

    value: float | None
    sample: int
    absent: str | None = None


@dataclass(frozen=True, slots=True)
class OutOfSample:
    """The in-sample winner (a position) and its returns on both sides of the holdout."""

    winner: int | None
    in_sample_mean: float | None
    in_sample_sharpe: float | None
    oos_mean: float | None
    oos_sharpe: float | None
    absent: str | None = None


@dataclass(frozen=True, slots=True)
class WalkForward:
    """The concatenated returns of each fold's selected trial."""

    mean: float | None
    sharpe: float | None
    folds: int
    absent: str | None = None


@dataclass(frozen=True, slots=True)
class Perturbation:
    """The Sharpe and mean across perturbations, and whether the winner's edge collapses."""

    minimum: float
    median: float
    maximum: float
    collapses: bool
    mean_minimum: float
    mean_median: float
    mean_maximum: float


@dataclass(frozen=True, slots=True)
class Regime:
    """One regime's periods of a series."""

    mean: float | None
    sharpe: float | None
    periods: int
    absent: str | None = None


def sharpe(returns: Series) -> float:
    """Return the per-period mean over the sample standard deviation (ddof = 1).

    Not annualised. A series with zero variance, or under two periods, has Sharpe 0.
    """
    # A constant series is checked directly: its float mean can miss the value.
    if len(returns) < 2 or min(returns) == max(returns):
        return 0.0

    # fsum is exactly rounded, so the same returns in any order give the same
    # Sharpe. Different series with equal Sharpe can still differ in the last
    # bit; the tie rules compare with _order, which is exact.
    mean = math.fsum(returns) / len(returns)
    variance = math.fsum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    return 0.0 if variance == 0 else mean / math.sqrt(variance)


def out_of_sample(trials: Sequence[Series], holdout: int = 8) -> OutOfSample:
    """Pick the in-sample winner and score it on the last ``holdout`` periods (ADR-040 §1).

    Args:
        trials: Each succeeded trial's per-period returns over the full window.
        holdout: The pre-registered holdout, in periods.

    Returns:
        The winner's in-sample and out-of-sample mean and Sharpe.
    """
    periods = _periods(trials)
    in_sample = periods - holdout

    if holdout < _MINIMUM_SIDE or in_sample < _MINIMUM_SIDE:
        return OutOfSample(
            None, None, None, None, None,
            f"OOS needs {_MINIMUM_SIDE} periods on each side; it has {max(in_sample, 0)} "
            f"in-sample and {holdout} held out.",
        )  # fmt: skip

    winner = best_trial([t[:in_sample] for t in trials])
    before, after = trials[winner][:in_sample], trials[winner][in_sample:]

    return OutOfSample(
        winner, statistics.mean(before), sharpe(before), statistics.mean(after), sharpe(after)
    )


def walk_forward(trials: Sequence[Series], train: int = 8, test: int = 2) -> WalkForward:
    """Select on a rolling ``train`` window, record the next ``test`` periods (ADR-040 §2).

    When ``train`` plus whole folds does not fill the window, the earliest
    periods are dropped, so the last fold ends on the last period.
    """
    if train < 2 or test < 1:
        raise ValueError(f"train must be at least 2 and test at least 1, not {train} and {test}.")

    periods = _periods(trials)
    folds = max(periods - train, 0) // test

    if folds < _MINIMUM_FOLDS:
        return WalkForward(
            None, None, folds, f"Walk-forward needs {_MINIMUM_FOLDS} folds; it has {folds}."
        )

    start = periods - train - folds * test
    selected: list[float] = []

    for fold in range(folds):
        begin = start + fold * test
        winner = best_trial([t[begin : begin + train] for t in trials])
        selected.extend(trials[winner][begin + train : begin + train + test])

    return WalkForward(statistics.mean(selected), sharpe(selected), folds)


def perturbation(winner: Series, perturbed: Sequence[Series]) -> Perturbation:
    """Summarise the perturbations' Sharpe and mean against the winner (ADR-040 §3).

    The edge collapses when the median Sharpe is at most half the winner's, or
    when the winner's Sharpe is not positive: there is no edge to keep.
    """
    if not perturbed:
        raise ValueError("Perturbation needs at least one perturbed trial.")

    ratios = [sharpe(series) for series in perturbed]
    means = [statistics.fmean(series) for series in perturbed]
    median = statistics.median(ratios)
    edge = sharpe(winner)

    return Perturbation(
        min(ratios),
        median,
        max(ratios),
        edge <= 0 or median <= edge / 2,
        min(means),
        statistics.median(means),
        max(means),
    )


def regime_labels(index: Series, starts: Sequence[int], lookback: int = 60) -> list[str | None]:
    """Label each period by its starting session: the index above its trailing mean or not.

    Read point in time (ADR-040 §4): only sessions up to and including the
    start are used. ``None`` where fewer than ``lookback`` sessions exist.
    """
    labels: list[str | None] = []

    for start in starts:
        if not 0 <= start < len(index):
            raise ValueError(f"Period start {start} is outside an index of {len(index)} sessions.")

        if start + 1 < lookback:
            labels.append(None)
            continue

        trailing = statistics.mean(index[start + 1 - lookback : start + 1])
        labels.append("up" if index[start] > trailing else "down")

    return labels


def regime_split(returns: Series, labels: Sequence[str | None]) -> dict[str, Regime]:
    """Split a series by regime label; unlabelled periods are left out (ADR-040 §4)."""
    if len(returns) != len(labels):
        raise ValueError(f"{len(returns)} returns but {len(labels)} labels.")

    split: dict[str, Regime] = {}

    for regime in _REGIMES:
        chosen = [r for r, label in zip(returns, labels, strict=True) if label == regime]

        if len(chosen) < _MINIMUM_REGIME:
            split[regime] = Regime(
                None, None, len(chosen),
                f"A regime needs {_MINIMUM_REGIME} periods; '{regime}' has {len(chosen)}.",
            )  # fmt: skip
        else:
            split[regime] = Regime(statistics.mean(chosen), sharpe(chosen), len(chosen))

    return split


def member_mean_index(dataset: Dataset) -> list[float]:
    """The regime index (ADR-040 §4): the members' equal-weight daily return, cumulated.

    One value per ``dataset.sessions``, starting at 1. A session's return is the
    mean, over the instruments that are members on it and have a bar on it and
    on the session before, of their adjusted close-to-close return. A mean of
    returns, not of price levels, so neither a high price nor a membership
    change moves it. Point in time: the value at a session reads nothing later.
    """
    sessions = dataset.sessions
    index = [1.0]
    bars: dict[str, Mapping[date, Bar]] = {}

    for before, session in itertools.pairwise(sessions):
        returns = []

        for member in sorted(dataset.members_on(session)):
            held = bars.setdefault(member, dataset.bars_of(member))

            if session in held and before in held and held[before].close > 0:
                returns.append(float(held[session].close / held[before].close) - 1)

        index.append(index[-1] * (1 + (math.fsum(returns) / len(returns) if returns else 0.0)))

    return index if sessions else []


def deflated_sharpe(trials: Sequence[Series], trial_count: int) -> Outcome:
    """The in-sample winner's Deflated Sharpe Ratio (Bailey & López de Prado, 2014).

    Args:
        trials: The succeeded trials' in-sample returns (N_s of them).
        trial_count: N, every non-reproduction run, failed included, read
            from U9 with :func:`trial_count`.

    Returns:
        The DSR with T, the in-sample period count, as its sample.
    """
    periods = _periods(trials)

    if trial_count < len(trials):
        raise ValueError(f"N = {trial_count} is below the {len(trials)} succeeded trials.")

    if trial_count < 2 or periods < _MINIMUM_DSR_PERIODS:
        return Outcome(
            None,
            periods,
            f"DSR needs N >= 2 and T >= {_MINIMUM_DSR_PERIODS}; N = {trial_count}, T = {periods}.",
        )

    ratios = [sharpe(t) for t in trials]
    variance = statistics.variance(ratios) if len(ratios) > 1 else 0.0
    z = NormalDist()
    threshold = math.sqrt(variance) * (
        (1 - _EULER_GAMMA) * z.inv_cdf(1 - 1 / trial_count)
        + _EULER_GAMMA * z.inv_cdf(1 - 1 / (trial_count * math.e))
    )

    winner = best_trial(trials)
    best = ratios[winner]
    skew, kurtosis = _moments(trials[winner])
    spread = 1 - skew * best + (kurtosis - 1) / 4 * best**2

    if spread <= 0:
        return Outcome(None, periods, "The winner's moments leave the DSR undefined.")

    return Outcome(z.cdf((best - threshold) * math.sqrt(periods - 1) / math.sqrt(spread)), periods)


def pbo(trials: Sequence[Series], partitions: int = 4) -> Outcome:
    """Probability of Backtest Overfitting by CSCV (Bailey et al., 2017, §2).

    Args:
        trials: The succeeded trials' in-sample returns (N_s of them).
        partitions: S, the even number of row blocks.

    Returns:
        PBO with the number of combinations, C(S, S/2), as its sample.
    """
    if partitions < 2 or partitions % 2:
        raise ValueError(f"partitions must be even and at least 2, not {partitions}.")

    periods = _periods(trials)
    combinations = math.comb(partitions, partitions // 2)

    if len(trials) < 2 or periods < 2 * partitions:
        return Outcome(
            None,
            combinations,
            f"PBO needs N_s >= 2 and T >= {2 * partitions}; N_s = {len(trials)}, T = {periods}.",
        )

    size = periods // partitions
    drop = periods % partitions  # the earliest rows
    blocks = [range(drop + b * size, drop + (b + 1) * size) for b in range(partitions)]
    overfit = 0

    for chosen in itertools.combinations(range(partitions), partitions // 2):
        inside = [row for b in chosen for row in blocks[b]]
        outside = [row for b in range(partitions) if b not in chosen for row in blocks[b]]
        best = best_trial([[t[row] for row in inside] for t in trials])
        out = [[t[row] for row in outside] for t in trials]
        orders = [_order(series, out[best]) for series in out]
        below = sum(order < 0 for order in orders)
        tied = sum(order == 0 for order in orders)
        rank = below + (tied + 1) / 2  # average rank among ties, ascending from 1

        # lambda = ln(w / (1 - w)) <= 0 exactly when w <= 1/2.
        overfit += rank / (len(trials) + 1) <= 0.5

    return Outcome(overfit / combinations, combinations)


def trial_count(
    connection: psycopg.Connection[Any], experiment: str, schema: str = "research"
) -> int:
    """Return N: the experiment's non-reproduction runs in U9, failed included."""
    row = connection.execute(
        sql.SQL(
            "SELECT count(*) FROM {} r JOIN {} e ON e.id = r.experiment_id "
            "WHERE e.name = %s AND r.reproduces_run_id IS NULL"
        ).format(sql.Identifier(schema, "runs"), sql.Identifier(schema, "experiments")),
        (experiment,),
    ).fetchone()

    return int(row[0]) if row else 0


def _periods(trials: Sequence[Series]) -> int:
    if not trials:
        raise ValueError("At least one trial is needed.")

    lengths = {len(t) for t in trials}

    if len(lengths) != 1:
        raise ValueError(f"Every trial must cover the same periods, not {sorted(lengths)}.")

    return lengths.pop()


def best_trial(trials: Sequence[Series]) -> int:
    """Return the position of the highest Sharpe; a tie goes to the lowest (``trial_index``)."""
    best = 0

    for position in range(1, len(trials)):
        if _order(trials[position], trials[best]) > 0:
            best = position

    return best


def _order(left: Series, right: Series) -> int:
    # -1, 0 or 1 as left's Sharpe is below, equal to or above right's, exactly:
    # floats decide unless they are within rounding, then rationals do.
    a, b = sharpe(left), sharpe(right)

    if not math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12):
        return (a > b) - (a < b)

    x, y = _exact_key(left), _exact_key(right)
    return (x > y) - (x < y)


def _exact_key(returns: Series) -> Fraction:
    # sign x mean^2 / variance, in rationals: it orders series as their Sharpe does.
    values = [Fraction(r) for r in returns]

    if len(values) < 2 or min(values) == max(values):
        return Fraction(0)

    mean = sum(values, Fraction(0)) / len(values)
    variance = sum(((v - mean) ** 2 for v in values), Fraction(0)) / (len(values) - 1)
    return (1 if mean > 0 else -1) * mean**2 / variance


def _moments(returns: Series) -> tuple[float, float]:
    # Population skewness and non-excess kurtosis; a flat series counts as normal.
    mean = statistics.fmean(returns)
    second = statistics.fmean([(r - mean) ** 2 for r in returns])

    if second == 0:
        return 0.0, 3.0

    third = statistics.fmean([(r - mean) ** 3 for r in returns])
    fourth = statistics.fmean([(r - mean) ** 4 for r in returns])
    return third / second**1.5, fourth / second**2
