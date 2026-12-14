"""A backtest's artifacts on disk, and their rows in ``research.run_artifacts`` (ADR-039 rule 10).

A run writes three JSON files under ``<root>/runs/<run_id>/``: the daily equity
curve, the trade log and the per-period returns that sprint 13's PBO reads. The
table holds each file's kind, its path relative to the root and its SHA-256, so
the store can move between machines (the DB hand-over carries the root as
``artifacts.tgz``) and a reader can prove a file is the one recorded.

Each file is written to a temporary name and renamed into place, so a crash
leaves no half-written file behind a recorded row. The files are written before
the run's transaction, so a rollback (a lost lease, a DB error) leaves
``runs/<run_id>/`` orphaned with no row: harmless, as nothing reads a folder
without its row, and removable. Numbers are written as
decimal strings, never binary floats, except the per-period returns, which are
floats already.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql

from personal_quant.backtesting.engine import BacktestResult

__all__ = [
    "KINDS",
    "ArtifactIntegrityError",
    "StoredArtifact",
    "insert_artifacts",
    "read_artifact",
    "write_artifacts",
]

KINDS = ("equity", "trades", "period_returns")
"""The artifacts every backtest run stores, by ``run_artifacts.kind``."""


class ArtifactIntegrityError(RuntimeError):
    """A stored artifact is missing, outside the root, or no longer hashes to its row."""


@dataclass(frozen=True, slots=True)
class StoredArtifact:
    """One artifact as ``research.run_artifacts`` records it."""

    kind: str
    path: str  # POSIX, relative to the artifact root
    sha256: str


def write_artifacts(root: Path, result: BacktestResult) -> list[StoredArtifact]:
    """Write a run's artifacts under ``root`` and return the rows to record.

    Args:
        root: The artifact root (``PQT_ARTIFACT_ROOT``).
        result: The backtest's result; its run id names the folder.

    Returns:
        One row per artifact, in ``KINDS`` order.
    """
    content = {
        "equity": [{"session": d.isoformat(), "equity": str(v)} for d, v in result.equity.items()],
        "trades": [_trade(trade) for trade in result.trades],
        "period_returns": [
            {"start": p.start.isoformat(), "end": p.end.isoformat(), "value": p.value}
            for p in result.period_returns
        ],
    }
    folder = PurePosixPath("runs") / str(result.run.run_id)
    stored: list[StoredArtifact] = []

    for kind in KINDS:
        payload = json.dumps(content[kind], separators=(",", ":"), sort_keys=True).encode("utf-8")
        relative = folder / f"{kind}.json"
        _write_atomically(root / relative, payload)
        stored.append(StoredArtifact(kind, str(relative), hashlib.sha256(payload).hexdigest()))

    return stored


def insert_artifacts(
    cursor: psycopg.Cursor[Any], schema: str, run_id: UUID, artifacts: list[StoredArtifact]
) -> None:
    """Record a run's artifact rows, inside the transaction that records the run.

    Args:
        cursor: A cursor in that transaction.
        schema: The research schema.
        run_id: The run.
        artifacts: The rows ``write_artifacts`` returned.
    """
    table = sql.Identifier(schema, "run_artifacts")

    for artifact in artifacts:
        cursor.execute(
            sql.SQL("INSERT INTO {} (run_id, kind, path, sha256) VALUES (%s, %s, %s, %s)").format(
                table
            ),
            (run_id, artifact.kind, artifact.path, artifact.sha256),
        )


def read_artifact(root: Path, artifact: StoredArtifact) -> Any:  # noqa: ANN401 - JSON
    """Read an artifact, refusing one that does not hash to its row.

    Args:
        root: The artifact root.
        artifact: The recorded row.

    Returns:
        The artifact's parsed JSON.

    Raises:
        ArtifactIntegrityError: The path leaves the root, the file is missing,
            or its bytes do not hash to the recorded SHA-256.
    """
    relative = PurePosixPath(artifact.path)

    if relative.is_absolute() or ".." in relative.parts:
        raise ArtifactIntegrityError(f"Artifact path {artifact.path!r} is outside the root.")

    path = root.joinpath(*relative.parts)

    try:
        payload = path.read_bytes()
    except FileNotFoundError:
        raise ArtifactIntegrityError(f"Artifact {artifact.path} is missing.") from None

    digest = hashlib.sha256(payload).hexdigest()

    if digest != artifact.sha256:
        raise ArtifactIntegrityError(
            f"Artifact {artifact.path} hashes to {digest}, not the recorded {artifact.sha256}."
        )

    return json.loads(payload)


def _trade(trade: Any) -> Mapping[str, Any]:  # noqa: ANN401 - engine.Trade
    return {
        "session": trade.session.isoformat(),
        "instrument_id": trade.instrument_id,
        "side": trade.side,
        "target_quantity": str(trade.target_quantity),
        "filled_quantity": str(trade.filled_quantity),
        "price": str(trade.price),
        "adjusted_quantity": str(trade.adjusted_quantity),
        "adjusted_price": str(trade.adjusted_price),
        "reason": trade.reason,
        "flags": sorted(trade.flags),
    }


def _write_atomically(path: Path, payload: bytes) -> None:
    """Write to a temporary sibling, flush it to disk, then rename it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")

    with temporary.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())

    os.replace(temporary, path)
