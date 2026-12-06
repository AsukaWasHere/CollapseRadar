"""Tests for the 4-signal CollapseRadar synthetic-rot detection engine."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from collapseradar.detectors import (
    analyze_snapshot,
    detect_compressibility,
    detect_near_dupes,
    detect_semantic_spread,
    detect_tail_loss,
)
from collapseradar.generator import generate_rot_dataset
from collapseradar.ingest import discover_snapshots


def test_monotonic_separation_blind_detectors(tmp_path: Path) -> None:
    """All 4 blind detectors separate 0% -> 10% -> 30% -> 60% rot without ground-truth access."""
    raw_dir = tmp_path / "rot_raw"
    blind_dir = tmp_path / "rot_blind"
    blind_dir.mkdir()

    schedule = [0.0, 0.05, 0.10, 0.30, 0.45, 0.60]
    generate_rot_dataset(
        output_dir=raw_dir,
        rows_per_snapshot=3_000,
        snapshots=6,
        seed=42,
        rot_schedule=schedule,
    )

    # Strip ground-truth & id columns so detectors operate 100% blind on text + category only.
    for parquet_file in sorted(raw_dir.glob("*.parquet")):
        pl.read_parquet(parquet_file).select("category", "text").write_parquet(
            blind_dir / parquet_file.name
        )

    manifest = discover_snapshots(blind_dir)
    assert manifest.text_column == "text"
    assert manifest.category_column == "category"
    assert len(manifest.snapshots) == 6

    results = []
    baseline_rare_count: int | None = None
    for snap in manifest.snapshots:
        assert snap.ground_truth_rot_rate is None
        sig = analyze_snapshot(
            snap,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
            baseline_rare_token_count=baseline_rare_count,
        )
        if baseline_rare_count is None:
            baseline_rare_count = sig.tail_loss.rare_token_count
        results.append(sig)

    print("\n--- Blind Detector Progression (0% -> 60% rot) ---")
    for rot_pct, sig in zip(schedule, results, strict=True):
        print(
            f"{sig.snapshot_id} (rot={rot_pct * 100:4.1f}%): "
            f"H_tok={sig.tail_loss.token_entropy_bits:.3f} | "
            f"H_cat={sig.tail_loss.category_entropy_bits or 0.0:.3f} | "
            f"near_dup={sig.near_dupes.near_dup_rate:.4f} | "
            f"zstd={sig.compressibility.mean_compression_ratio:.3f}x | "
            f"cos_dist={sig.semantic_spread.mean_pairwise_cosine_dist:.4f} | "
            f"eff_rank={sig.semantic_spread.effective_rank:.2f} | "
            f"time={sig.total_duration_ms:.1f}ms"
        )

    first = results[0]
    mid_10 = results[2]
    mid_30 = results[3]
    last = results[-1]

    # 1. Tail loss: token & category entropy, rare-token survival, and TTR drop as rot rises
    assert first.tail_loss.token_entropy_bits > last.tail_loss.token_entropy_bits
    assert first.tail_loss.type_token_ratio > mid_30.tail_loss.type_token_ratio
    assert mid_30.tail_loss.type_token_ratio > last.tail_loss.type_token_ratio
    assert (first.tail_loss.category_entropy_bits or 0.0) > (
        mid_30.tail_loss.category_entropy_bits or 0.0
    )
    assert (mid_30.tail_loss.category_entropy_bits or 0.0) > (
        last.tail_loss.category_entropy_bits or 0.0
    )
    assert mid_30.tail_loss.rare_token_survival_ratio < 0.85
    assert last.tail_loss.rare_token_survival_ratio < 0.65
    assert len(first.tail_loss.zipf_curve) > 10

    # 2. Near-dupes: rises sharply across 0% -> 10% -> 30% -> 60%
    assert first.near_dupes.near_dup_rate < mid_10.near_dupes.near_dup_rate
    assert mid_10.near_dupes.near_dup_rate < mid_30.near_dupes.near_dup_rate
    assert mid_30.near_dupes.near_dup_rate < last.near_dupes.near_dup_rate
    assert last.near_dupes.near_dup_rate > 0.40
    assert len(last.near_dupes.top_clusters) >= 1

    # 3. Compressibility: Zstd ratio rises sharply
    assert (
        first.compressibility.mean_compression_ratio < mid_30.compressibility.mean_compression_ratio
    )
    assert (
        mid_30.compressibility.mean_compression_ratio < last.compressibility.mean_compression_ratio
    )
    assert last.compressibility.p90_compression_ratio >= last.compressibility.mean_compression_ratio

    # 4. Semantic spread: pairwise cosine distance and effective rank drop measurably
    assert (
        first.semantic_spread.mean_pairwise_cosine_dist
        > last.semantic_spread.mean_pairwise_cosine_dist
    )
    assert first.semantic_spread.effective_rank > mid_30.semantic_spread.effective_rank
    assert mid_30.semantic_spread.effective_rank > last.semantic_spread.effective_rank
    assert (
        last.semantic_spread.top5_pca_variance_ratio > first.semantic_spread.top5_pca_variance_ratio
    )


def test_edge_case_empty_text_rows(tmp_path: Path) -> None:
    """Empty and null text rows are handled gracefully without errors."""
    ds_dir = tmp_path / "empty_ds"
    ds_dir.mkdir()
    pl.DataFrame({"text": pl.Series("text", ["", "   ", None, ""], dtype=pl.String)}).write_parquet(
        ds_dir / "2026-01.parquet"
    )

    manifest = discover_snapshots(ds_dir, text_column="text")
    sig = analyze_snapshot(manifest.snapshots[0], text_column="text")

    assert sig.row_count == 4
    assert sig.tail_loss.vocab_size == 0
    assert sig.tail_loss.token_entropy_bits == 0.0
    assert sig.near_dupes.near_dup_rate == 0.0
    assert sig.near_dupes.cluster_count == 0
    assert sig.compressibility.blocks_measured == 0
    assert sig.semantic_spread.sample_size == 0


def test_edge_case_identical_snapshot(tmp_path: Path) -> None:
    """100%-duplicate snapshot yields ~1.0 near_dup_rate and collapsed semantic variance."""
    ds_dir = tmp_path / "identical_ds"
    ds_dir.mkdir()
    repeated = "It is important to note that the system consistently meets expectations."
    pl.DataFrame({"text": [repeated] * 500}).write_parquet(ds_dir / "2026-01.parquet")

    manifest = discover_snapshots(ds_dir, text_column="text")
    sig = analyze_snapshot(manifest.snapshots[0], text_column="text")

    assert sig.near_dupes.exact_dup_rate == pytest.approx(499 / 500, abs=1e-4)
    assert sig.near_dupes.near_dup_rate >= 0.99
    assert sig.near_dupes.cluster_count == 1
    assert sig.near_dupes.largest_cluster_size == 500
    assert sig.semantic_spread.mean_pairwise_cosine_dist == pytest.approx(0.0, abs=1e-6)
    assert sig.semantic_spread.effective_rank == pytest.approx(1.0, abs=1e-4)
    assert sig.compressibility.mean_compression_ratio > 10.0


def test_edge_case_unicode_and_standalone_detectors(tmp_path: Path) -> None:
    """Unicode rows and standalone detector entry points work cleanly."""
    ds_dir = tmp_path / "unicode_ds"
    ds_dir.mkdir()
    rows = [
        "Café telemetry reported latency spike in München for shard über-12 🚀",
        "Naïve retry policy stabilized Tokyo gateway 日本語ログ confirmed clean",
        "Résumé parser exhausted buffer pool under bursty UTF-8 payload €100",
        "São Paulo edge cache rotated TLS keys without client disconnects",
    ] * 10
    pl.DataFrame({"text": rows}).write_parquet(ds_dir / "2026-01.parquet")

    manifest = discover_snapshots(ds_dir, text_column="text")
    snap = manifest.snapshots[0]

    tail = detect_tail_loss(snap, "text")
    dupes = detect_near_dupes(snap, "text")
    comp = detect_compressibility(snap, "text")
    sem = detect_semantic_spread(snap, "text")

    assert tail.vocab_size > 15
    assert tail.token_entropy_bits > 3.0
    assert dupes.exact_dup_rate == pytest.approx(0.9, abs=1e-4)
    assert comp.blocks_measured >= 1
    assert sem.sample_size == 40
    assert sem.mean_pairwise_cosine_dist > 0.3
