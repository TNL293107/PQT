"""How a backtest is recorded as a U9 trial (ADR-039 rule 10).

Moved out of :mod:`~personal_quant.backtesting.engine` unchanged, to keep each
file under the project's 800-line limit.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import TYPE_CHECKING

from personal_quant.research.protocols import Lookback

if TYPE_CHECKING:
    from personal_quant.backtesting.engine import BacktestConfig, Weigh

__all__ = ["STRATEGY", "experiment_name", "run_parameters"]

STRATEGY = "backtest"
"""The U9 strategy every backtest run records (ADR-039 rule 10)."""

_FIXED_TARGETS = "fixed_targets"
"""The constructor named in the experiment when the run is given weights, not a constructor."""

_EXPERIMENT_NAME = re.compile(r"[a-z0-9][a-z0-9_\-./]{0,127}")
"""The Domain's experiment alphabet (``Experiment.cs``; the worker's ``_EXPERIMENT``)."""

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def experiment_name(dataset_id: str, constructor: str | None) -> str:
    """The U9 experiment a backtest is a trial of: ``backtest/{dataset_id}/{constructor}``.

    Rule 10's "its own experiment", made concrete by Lead decision C (revision
    3): one per dataset and portfolio constructor. A changed cost, cap or
    capital is a new trial of it, told apart by its ``params`` hash, so
    ``trial_count`` counts every configuration tried; a changed constructor is
    another experiment. The constructor is written in lower snake_case
    (``TopQuantile`` is ``top_quantile``); a run given fixed weights rather than
    a constructor is named ``fixed_targets``.

    Raises:
        ValueError: The name is outside the Domain's experiment alphabet
            (``Experiment.cs``, the worker's ``_EXPERIMENT``).
    """
    name = f"{STRATEGY}/{dataset_id}/{_snake(constructor or _FIXED_TARGETS)}"

    if _EXPERIMENT_NAME.fullmatch(name) is None:
        raise ValueError(
            f"The experiment name {name!r} is not one the Domain accepts: lower-case letters, "
            "digits and _ - . / only, at most 128 characters."
        )

    return name


def _snake(name: str) -> str:
    """``TopQuantile`` -> ``top_quantile``, ``HTTPServer`` -> ``http_server``."""
    return _CAMEL_BOUNDARY.sub("_", name).lower()


def run_parameters(
    targets: Mapping[date, Mapping[str, float]] | Weigh,
    config: BacktestConfig,
    settle_days: int,
    rebalances: Sequence[date] | None,
    lookback: Lookback | None,
    strategy: str | None,
    constructor: str | None,
) -> dict[str, object]:
    """Every input that changes the result, so a changed one is a new trial (rule 10)."""
    costs = config.costs
    parameters: dict[str, object] = {
        "strategy": strategy or getattr(targets, "__qualname__", "fixed_targets"),
        "constructor": constructor,
        "costs": {
            "buy_fee": costs.buy_fee,
            "sell_fee": costs.sell_fee,
            "sell_tax": costs.sell_tax,
            "spread": costs.spread,
            "slippage": costs.slippage,
        },
        "participation": config.participation,
        "initial_capital": str(config.initial_capital),
        "lot": config.lot,
        "settle_days": settle_days,
    }

    if callable(targets):
        parameters["rebalances"] = [t.isoformat() for t in rebalances or ()]
        parameters["lookback"] = None if lookback is None else lookback.sessions
    else:
        rendered = {t.isoformat(): dict(sorted(w.items())) for t, w in sorted(targets.items())}
        canonical = json.dumps(rendered, sort_keys=True, separators=(",", ":"))
        parameters["targets_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return parameters
