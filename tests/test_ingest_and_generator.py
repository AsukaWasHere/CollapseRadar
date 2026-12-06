"""Tests for out-of-core multi-snapshot ingestion and vectorized dataset generation."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter

import polars as pl
import pytest
from typer.testing import CliRunner

from collapseradar.cli import app
from collapseradar.generator import DEFAULT_ROT_SCHEDULE, generate_rot_dataset
from collapseradar.ingest import discover_snapshots, iter_snapshot_batches

runner = CliRunner()


def test_generate_and_discover_parquet_snapshots(tmp_path: Path) -> None:
    """Generator builds 12k rows across 6 snapshots matching exact rot schedule."""
    out_dir = tmp_path / "rot_parquet"
    manifest = generate_rot_dataset(
        output_dir=out_dir,
        rows_per_snapshot=2_000,
        snapshots=6,
        seed=42,
    )

    assert manifest.text_column == "text"
    assert manifest.category_column == "category"
    assert manifest.total_rows == 12_000
    assert manifest.total_size_bytes > 0
    assert [s.snapshot_id for s in manifest.snapshots] == [
        "2026-01",
        "2026-02",
        "2026-03",
        "2026-04",
        "2026-05",
        "2026-06",
    ]

    for snap, expected_rot in zip(manifest.snapshots, DEFAULT_ROT_SCHEDULE, strict=True):
        assert snap.row_count == 2_000
        assert snap.null_text_count == 0
        assert snap.avg_char_len > 60.0
        assert snap.ground_truth_rot_rate == pytest.approx(expected_rot, abs=1e-6)
        assert "text" in snap.column_schema

    # Verify streaming batch iteration yields all rows cleanly
    total_streamed = 0
    for batch in iter_snapshot_batches(manifest.snapshots[0], "text", batch_size=750):
        assert batch.num_rows <= 750
        assert "text" in batch.schema.names
        total_streamed += batch.num_rows
    assert total_streamed == 2_000


def test_discover_snapshots_jsonl_csv_hive_and_single_file(tmp_path: Path) -> None:
    """discover_snapshots supports JSONL, CSV, Hive folders, and single partitioned files."""
    parquet_dir = tmp_path / "src_parquet"
    generate_rot_dataset(
        output_dir=parquet_dir,
        rows_per_snapshot=300,
        snapshots=2,
        seed=7,
        rot_schedule=[0.0, 0.5],
    )

    jsonl_dir = tmp_path / "jsonl_ds"
    csv_dir = tmp_path / "csv_ds"
    hive_dir = tmp_path / "hive_ds"
    jsonl_dir.mkdir()
    csv_dir.mkdir()

    combined_frames: list[pl.DataFrame] = []
    for snap_id in ("2026-01", "2026-02"):
        df = pl.read_parquet(parquet_dir / f"{snap_id}.parquet").rename(
            {"text": "review", "category": "topic"}
        )
        df.write_ndjson(jsonl_dir / f"{snap_id}.jsonl")
        df.write_csv(csv_dir / f"{snap_id}.csv")

        part_dir = hive_dir / f"snapshot={snap_id}"
        part_dir.mkdir(parents=True)
        df.write_parquet(part_dir / "part-0.parquet")
        combined_frames.append(df)

    single_file = tmp_path / "combined.parquet"
    pl.concat(combined_frames).write_parquet(single_file)

    for target in (jsonl_dir, csv_dir, hive_dir, single_file):
        manifest = discover_snapshots(target)
        assert manifest.text_column == "review"
        assert manifest.category_column == "topic"
        assert [s.snapshot_id for s in manifest.snapshots] == ["2026-01", "2026-02"]
        assert manifest.total_rows == 600
        assert manifest.snapshots[0].ground_truth_rot_rate == pytest.approx(0.0, abs=1e-6)
        assert manifest.snapshots[1].ground_truth_rot_rate == pytest.approx(0.5, abs=1e-6)

        streamed_rows = sum(
            batch.num_rows
            for snap in manifest.snapshots
            for batch in iter_snapshot_batches(snap, manifest.text_column, batch_size=120)
        )
        assert streamed_rows == 600


def test_auto_detect_longest_string_column(tmp_path: Path) -> None:
    """When standard text names are absent, ingest picks the longest string column."""
    ds_dir = tmp_path / "custom_cols"
    ds_dir.mkdir()
    df = pl.DataFrame(
        {
            "record_code": ["A1", "B2", "C3"],
            "domain": ["compute", "storage", "auth"],
            "narrative_payload": [
                "Detailed diagnostic trace covering high latency during bursty ingestion.",
                "Replica synchronization recovered after transient network partition.",
                "Bearer token verification rotated keys cleanly without client drops.",
            ],
        }
    )
    df.write_parquet(ds_dir / "2026-01.parquet")

    manifest = discover_snapshots(ds_dir)
    assert manifest.text_column == "narrative_payload"
    assert manifest.category_column == "domain"
    assert manifest.total_rows == 3


def test_cli_generate_demo(tmp_path: Path) -> None:
    """CLI generate-demo creates dataset and prints Rich summary table."""
    out_dir = tmp_path / "cli_demo"
    result = runner.invoke(
        app,
        [
            "generate-demo",
            "--out",
            str(out_dir),
            "--rows-per-snapshot",
            "400",
            "--snapshots",
            "3",
            "--seed",
            "99",
        ],
    )
    assert result.exit_code == 0
    assert "1,200 rows" in result.stdout
    assert (out_dir / "2026-01.parquet").exists()
    assert (out_dir / "2026-03.parquet").exists()


@pytest.mark.slow
def test_benchmark_one_million_rows(tmp_path: Path) -> None:
    """Generate and ingest 1,000,000 rows across 5 snapshots and report timing."""
    out_dir = tmp_path / "bench_1m"
    schedule = [0.0, 0.08, 0.22, 0.42, 0.62]

    t_gen_start = perf_counter()
    manifest = generate_rot_dataset(
        output_dir=out_dir,
        rows_per_snapshot=200_000,
        snapshots=5,
        seed=42,
        rot_schedule=schedule,
    )
    t_gen_elapsed = perf_counter() - t_gen_start

    t_disc_start = perf_counter()
    discovered = discover_snapshots(out_dir)
    t_disc_elapsed = perf_counter() - t_disc_start

    t_stream_start = perf_counter()
    streamed_total = 0
    for snap in discovered.snapshots:
        for batch in iter_snapshot_batches(snap, discovered.text_column, batch_size=50_000):
            streamed_total += batch.num_rows
    t_stream_elapsed = perf_counter() - t_stream_start

    total_mb = discovered.total_size_bytes / (1024 * 1024)
    print(
        f"\n[1M Benchmark] generate={t_gen_elapsed:.2f}s | "
        f"discover={t_disc_elapsed:.2f}s | stream={t_stream_elapsed:.2f}s | "
        f"disk={total_mb:.2f} MB | rows={manifest.total_rows:,}"
    )

    assert manifest.total_rows == 1_000_000
    assert discovered.total_rows == 1_000_000
    assert streamed_total == 1_000_000
    assert len(discovered.snapshots) == 5
    for snap, expected_rot in zip(discovered.snapshots, schedule, strict=True):
        assert snap.row_count == 200_000
        assert snap.ground_truth_rot_rate == pytest.approx(expected_rot, abs=1e-6)
