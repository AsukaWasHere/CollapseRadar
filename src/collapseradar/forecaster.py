"""Timeline forecaster: converts 4-signal snapshots into CollapseRadar reports & alerts."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from collapseradar.models import (
    CollapseAlert,
    DatasetManifest,
    RadarReport,
    RotSignals,
    SnapshotMeta,
    SnapshotReport,
    SnapshotSignals,
)


def _status_from_score(rot_score: float) -> tuple[str, int]:
    if rot_score >= 0.60:
        return "critical", 2
    if rot_score >= 0.30:
        return "warning", 1
    return "healthy", 0


def evaluate_timeline(
    manifest: DatasetManifest,
    snapshot_signals: Sequence[SnapshotSignals],
    run_id: str | None = None,
) -> RadarReport:
    """Evaluate a chronological sequence of snapshot signals into a RadarReport."""
    resolved_run_id = run_id or f"run-{uuid4().hex[:10]}"
    if not snapshot_signals:
        return RadarReport(
            run_id=resolved_run_id,
            generated_at=datetime.now(UTC),
            snapshots=[],
            alerts=[],
            overall_status="healthy",
            snapshot_signals=[],
        )

    source_by_id = {snap.snapshot_id: snap for snap in manifest.snapshots}
    baseline = snapshot_signals[0]
    base_entropy = max(1e-6, baseline.tail_loss.token_entropy_bits)
    base_comp = max(1.0, baseline.compressibility.mean_compression_ratio)
    base_eff_rank = max(1.0, baseline.semantic_spread.effective_rank)
    base_cos_dist = max(0.05, baseline.semantic_spread.mean_pairwise_cosine_dist)

    snapshot_reports: list[SnapshotReport] = []
    alerts: list[CollapseAlert] = []
    worst_rank = 0
    alert_seq = 0

    for gen_idx, sig in enumerate(snapshot_signals):
        src = source_by_id.get(sig.snapshot_id)
        if src is None and gen_idx < len(manifest.snapshots):
            src = manifest.snapshots[gen_idx]

        source_path = src.source_path if src is not None else manifest.input_path
        byte_size = src.file_size_bytes if src is not None else 0
        row_count = src.row_count if src is not None else sig.row_count

        dup_rate = sig.near_dupes.near_dup_rate
        comp_ratio = max(0.01, sig.compressibility.mean_compression_ratio)
        tail_entropy_drop = max(0.0, base_entropy - sig.tail_loss.token_entropy_bits)

        dup_component = min(1.0, dup_rate / 0.50)
        tail_component = min(
            1.0,
            max(0.0, 1.0 - sig.tail_loss.rare_token_survival_ratio) / 0.50,
        )
        comp_component = min(1.0, max(0.0, (comp_ratio / base_comp) - 1.0) / 0.45)
        rank_component = min(
            1.0,
            max(0.0, 1.0 - (sig.semantic_spread.effective_rank / base_eff_rank)) / 0.45,
        )
        cos_drop = max(
            0.0, (base_cos_dist - sig.semantic_spread.mean_pairwise_cosine_dist) / base_cos_dist
        )
        cos_component = min(1.0, cos_drop / 0.15)

        rot_score = min(
            1.0,
            max(
                0.0,
                0.35 * dup_component
                + 0.25 * tail_component
                + 0.20 * comp_component
                + 0.20 * max(rank_component, cos_component),
            ),
        )
        rot_score = round(rot_score, 4)

        status_label, rank = _status_from_score(rot_score)
        if rank > worst_rank:
            worst_rank = rank

        meta = SnapshotMeta(
            snapshot_id=sig.snapshot_id,
            source_path=source_path,
            row_count=row_count,
            byte_size=byte_size,
            generation=gen_idx,
        )
        rot_signals = RotSignals(
            lexical_diversity=min(1.0, max(0.0, sig.tail_loss.type_token_ratio)),
            duplicate_rate=min(1.0, max(0.0, dup_rate)),
            compression_ratio=round(comp_ratio, 4),
            tail_entropy_drop=round(tail_entropy_drop, 4),
            synthetic_probability=rot_score,
        )
        snapshot_reports.append(
            SnapshotReport(
                meta=meta,
                signals=rot_signals,
                rot_score=rot_score,
                status="critical"
                if status_label == "critical"
                else "warning"
                if status_label == "warning"
                else "healthy",
            )
        )

        # Emit targeted early-warning alerts
        if dup_rate >= 0.15:
            alert_seq += 1
            alerts.append(
                CollapseAlert(
                    alert_id=f"alert-{alert_seq:03d}",
                    snapshot_id=sig.snapshot_id,
                    severity="critical" if dup_rate >= 0.35 else "high",
                    signal_name="near_dup_rate",
                    observed_value=round(dup_rate, 4),
                    threshold=0.15,
                    message=(
                        f"Near-duplicate storm detected in {sig.snapshot_id}: "
                        f"{dup_rate * 100:.1f}% redundant records."
                    ),
                )
            )
        if sig.tail_loss.rare_token_survival_ratio <= 0.75:
            alert_seq += 1
            alerts.append(
                CollapseAlert(
                    alert_id=f"alert-{alert_seq:03d}",
                    snapshot_id=sig.snapshot_id,
                    severity=(
                        "critical" if sig.tail_loss.rare_token_survival_ratio <= 0.55 else "medium"
                    ),
                    signal_name="rare_token_survival_ratio",
                    observed_value=round(sig.tail_loss.rare_token_survival_ratio, 4),
                    threshold=0.75,
                    message=(
                        f"Long-tail vocabulary erosion in {sig.snapshot_id}: "
                        f"{sig.tail_loss.rare_token_survival_ratio * 100:.1f}% rare tokens survive."
                    ),
                )
            )
        if comp_ratio >= base_comp * 1.20:
            alert_seq += 1
            alerts.append(
                CollapseAlert(
                    alert_id=f"alert-{alert_seq:03d}",
                    snapshot_id=sig.snapshot_id,
                    severity="high" if comp_ratio >= base_comp * 1.35 else "medium",
                    signal_name="compression_ratio",
                    observed_value=round(comp_ratio, 4),
                    threshold=round(base_comp * 1.20, 4),
                    message=(
                        f"Zstd compressibility surge in {sig.snapshot_id}: "
                        f"{comp_ratio:.2f}x (baseline {base_comp:.2f}x)."
                    ),
                )
            )
        if sig.semantic_spread.effective_rank <= base_eff_rank * 0.75:
            alert_seq += 1
            alerts.append(
                CollapseAlert(
                    alert_id=f"alert-{alert_seq:03d}",
                    snapshot_id=sig.snapshot_id,
                    severity=(
                        "critical"
                        if sig.semantic_spread.effective_rank <= base_eff_rank * 0.60
                        else "medium"
                    ),
                    signal_name="effective_rank",
                    observed_value=round(sig.semantic_spread.effective_rank, 2),
                    threshold=round(base_eff_rank * 0.75, 2),
                    message=(
                        f"Semantic diversity collapse in {sig.snapshot_id}: "
                        f"effective rank fell to {sig.semantic_spread.effective_rank:.1f}."
                    ),
                )
            )

    overall_status: Literal["healthy", "warning", "critical"] = (
        "critical" if worst_rank == 2 else "warning" if worst_rank == 1 else "healthy"
    )
    return RadarReport(
        run_id=resolved_run_id,
        generated_at=datetime.now(UTC),
        snapshots=snapshot_reports,
        alerts=alerts,
        overall_status=overall_status,
        snapshot_signals=list(snapshot_signals),
    )
