"""Single-pass streaming coordinator for all 4 CollapseRadar detectors."""

from __future__ import annotations

from time import perf_counter

import polars as pl

from collapseradar.detectors.compressibility import CompressibilityAccumulator
from collapseradar.detectors.near_dupes import NearDupesAccumulator
from collapseradar.detectors.semantic_spread import SemanticSpreadAccumulator
from collapseradar.detectors.tail_loss import TailLossAccumulator
from collapseradar.ingest import iter_snapshot_batches
from collapseradar.models import SnapshotSignals, SnapshotSource


def analyze_snapshot(
    snapshot: SnapshotSource,
    text_column: str,
    category_column: str | None = None,
    batch_size: int = 50_000,
    baseline_rare_token_count: int | None = None,
    seed: int = 42,
) -> SnapshotSignals:
    """Stream a snapshot once through all 4 blind detectors and return SnapshotSignals."""
    t0 = perf_counter()

    tail_acc = TailLossAccumulator(
        text_column=text_column,
        category_column=category_column,
    )
    dupes_acc = NearDupesAccumulator(
        text_column=text_column,
        expected_total_rows=snapshot.row_count,
    )
    comp_acc = CompressibilityAccumulator(
        text_column=text_column,
        seed=seed,
    )
    sem_acc = SemanticSpreadAccumulator(
        text_column=text_column,
        seed=seed,
    )

    cols = [text_column]
    if category_column is not None and category_column in snapshot.column_schema:
        cols.append(category_column)

    observed_rows = 0
    for batch in iter_snapshot_batches(
        snapshot,
        text_column=text_column,
        batch_size=batch_size,
        columns=cols,
    ):
        df = pl.from_arrow(batch)
        if not isinstance(df, pl.DataFrame):
            continue
        observed_rows += df.height
        tail_acc.update(df)
        dupes_acc.update(df)
        comp_acc.update(df)
        sem_acc.update(df)

    tail_res = tail_acc.finalize(baseline_rare_token_count=baseline_rare_token_count)
    dupes_res = dupes_acc.finalize()
    comp_res = comp_acc.finalize()
    sem_res = sem_acc.finalize()

    total_ms = round((perf_counter() - t0) * 1000.0, 2)
    return SnapshotSignals(
        snapshot_id=snapshot.snapshot_id,
        row_count=observed_rows,
        tail_loss=tail_res,
        near_dupes=dupes_res,
        compressibility=comp_res,
        semantic_spread=sem_res,
        total_duration_ms=total_ms,
    )
