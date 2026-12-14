"""Guards of ``personal_quant.validation`` the sprint 13 controls do not reach.

The controls and hand values are in ``test_validation_controls.py``. Every
number is invented (ADR-041).
"""

from __future__ import annotations

import pytest

from personal_quant import validation as v

FLAT = [0.01] * 12


def test_a_single_period_has_sharpe_0() -> None:
    assert v.sharpe([0.05]) == 0.0


@pytest.mark.parametrize("value", [0.1, 0.07, 1e-9, -0.3])
def test_a_constant_series_has_sharpe_0_whatever_its_float_mean(value: float) -> None:
    assert v.sharpe([value] * 3) == 0.0


def test_the_same_returns_in_another_order_give_the_same_sharpe() -> None:
    # Exact equality: PBO's average ranks and the winner's ties depend on it.
    returns = [0.013, -0.007, 0.021, 0.0004, -0.019, 0.008, 0.011]

    assert v.sharpe(returns) == v.sharpe(list(reversed(returns))) == v.sharpe(sorted(returns))


@pytest.mark.parametrize(
    "call",
    [
        lambda: v.walk_forward([FLAT], train=1, test=2),
        lambda: v.walk_forward([FLAT], train=8, test=0),
        lambda: v.perturbation(FLAT, []),
        lambda: v.regime_labels([100.0] * 5, [5], lookback=2),
        lambda: v.regime_split([0.01] * 3, ["up"] * 2),
        lambda: v.deflated_sharpe([FLAT, FLAT], trial_count=1),
        lambda: v.pbo([FLAT, FLAT], partitions=3),
        lambda: v.out_of_sample([], holdout=6),
        lambda: v.out_of_sample([FLAT, FLAT[:-1]], holdout=6),
    ],
)
def test_an_input_no_method_can_read_is_refused(call: object) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 - each guard has its own message
        call()  # type: ignore[operator]


def test_walk_forward_drops_the_earliest_periods_so_the_last_fold_ends_last() -> None:
    # 15 periods, train 8, test 2: 3 folds testing rows 9..14, so row 0 is
    # dropped. A wins every fold against flat B; row 8 is planted at 0.9, and a
    # fold that started at row 0 would test it.
    a = [0.02, 0.0] * 7 + [0.02]
    a[8] = 0.9

    result = v.walk_forward([a, [0.0] * 15], train=8, test=2)

    assert result.folds == 3
    assert result.mean == pytest.approx(0.01, abs=1e-12)


def test_a_flat_winner_scores_as_a_probabilistic_sharpe_of_one_half() -> None:
    # Both trials flat: V = 0 so SR0 = 0, and SR = 0 gives Phi(0).
    assert v.deflated_sharpe([FLAT, FLAT], trial_count=2).value == 0.5


def test_a_regime_with_no_periods_is_still_in_the_split_and_absent() -> None:
    split = v.regime_split([0.01] * 6, ["up"] * 6)

    assert set(split) == {"up", "down"}
    assert split["down"].periods == 0
    assert split["down"].mean is None
    assert split["down"].absent


# Both have Sharpe exactly 1/2 as rationals, but the floats give 0.5 and
# 0.49999999999999994: an exact tie that a float comparison breaks.
TIE_HIGH = [0.02, 0.02, 0.02, -0.02]
TIE_LOW = [0.02, 0.02, 0.0, -0.01]


def test_an_exact_tie_that_floats_split_goes_to_the_lowest_trial_index() -> None:
    assert v.sharpe(TIE_LOW) < v.sharpe(TIE_HIGH)  # the floats disagree

    result = v.out_of_sample([TIE_LOW * 2 + [0.01] * 6, TIE_HIGH * 2 + [-0.01] * 6], holdout=6)

    assert result.winner == 0
    assert result.oos_mean == pytest.approx(0.01, abs=1e-12)


def test_cscv_ranks_an_exact_tie_that_floats_split_as_a_tie() -> None:
    # S = 2, blocks of 4. J = first block: the second trial wins in-sample and
    # ties out of sample (w = 1.5 / 3 = 0.5, overfit). J = second block: the
    # exact tie goes to the first trial, last out of sample (w = 1/3). PBO = 1.
    # Ranked by float, both are 2/3: PBO 0.
    trials = [[0.01, -0.01, 0.01, -0.01, *TIE_LOW], [0.02, 0.0, 0.02, 0.0, *TIE_HIGH]]

    assert v.pbo(trials, partitions=2).value == 1.0


def test_dsr_with_a_skewed_winner_matches_the_formula() -> None:
    # Winner [0.06] + [0, 0.01] x 5 + [0]: SR 0.54678, gamma3 2.55389, gamma4 8.43601;
    # the other trial has Sharpe 0; N = 3, T = 12. With the skew's sign flipped
    # the DSR would be 0.66239.
    winner = [0.06] + [0.0, 0.01] * 5 + [0.0]

    result = v.deflated_sharpe([winner, [0.01, -0.01] * 6], trial_count=3)

    assert result.value == pytest.approx(0.964330459640869, abs=1e-12)


# Dyadic returns, so every Sharpe below is exact in floats.
EDGE = [k / 64 for k in (2, 2, 2, -2)]  # Sharpe 1/2
HALF = [k / 64 for k in (-4, 0, 0, 1, 1, 2, 2, 2)]  # Sharpe 1/4
ABOVE_HALF = [k / 64 for k in (-4, 0, 0, 1, 1, 2, 2, 3)]


def test_the_edge_collapses_at_exactly_half_the_winner_s_sharpe_and_not_above() -> None:
    assert (v.sharpe(EDGE), v.sharpe(HALF)) == (0.5, 0.25)
    assert v.sharpe(ABOVE_HALF) > 0.25

    assert v.perturbation(EDGE, [HALF] * 3).collapses
    assert not v.perturbation(EDGE, [ABOVE_HALF] * 3).collapses


def test_a_winner_without_a_positive_sharpe_has_no_edge_to_keep() -> None:
    # Lead ruling: Sharpe <= 0 collapses, even when every perturbation does better.
    loser = [-x for x in EDGE]

    assert v.perturbation(loser, [ABOVE_HALF] * 3).collapses
    assert v.perturbation([0.01] * 4, [ABOVE_HALF] * 3).collapses


def test_perturbation_summarises_the_mean_as_well_as_the_sharpe() -> None:
    result = v.perturbation(EDGE, [[0.01, 0.03], [0.0, 0.02], [0.04, 0.06]])

    assert (result.mean_minimum, result.mean_median, result.mean_maximum) == pytest.approx(
        (0.01, 0.02, 0.05), abs=1e-15
    )


def test_a_tiny_positive_sharpe_beats_a_tiny_negative_one() -> None:
    # Both within rounding of 0, so the exact comparison decides; it keeps the sign.
    up = [0.01 + 1e-14, -0.01] * 3
    down = [-x for x in up]
    assert 0 < v.sharpe(up) < 1e-12

    assert v.out_of_sample([down + [0.0] * 6, up + [0.0] * 6], holdout=6).winner == 1
