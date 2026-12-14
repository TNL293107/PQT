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
