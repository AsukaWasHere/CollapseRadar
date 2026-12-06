"""Smoke tests for CollapseRadar bootstrap, CLI, and Pydantic models."""

from __future__ import annotations

from datetime import UTC, datetime

from typer.testing import CliRunner

from collapseradar import __version__
from collapseradar.cli import app
from collapseradar.models import (
    CollapseAlert,
    QuarantineResult,
    RadarReport,
    RotSignals,
    SnapshotMeta,
    SnapshotReport,
)

runner = CliRunner()


def test_cli_help() -> None:
    """CLI --help renders cleanly and lists core subcommands."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command_name in ("version", "generate-demo", "scan", "quarantine", "serve"):
        assert command_name in result.stdout


def test_cli_version() -> None:
    """CLI version command reports the package version."""
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_models_json_round_trip() -> None:
    """All core Pydantic v2 models survive JSON serialization round-trips."""
    now = datetime(2026, 12, 6, 6, 0, 0, tzinfo=UTC)

    meta = SnapshotMeta(
        snapshot_id="snap-gen3",
        source_path="data/generated/gen3.parquet",
        created_at=now,
        row_count=50_000,
        byte_size=4_194_304,
        generation=3,
    )
    signals = RotSignals(
        lexical_diversity=0.42,
        duplicate_rate=0.18,
        compression_ratio=3.65,
        tail_entropy_drop=0.29,
        synthetic_probability=0.81,
    )
    snap_report = SnapshotReport(
        meta=meta,
        signals=signals,
        rot_score=0.74,
        status="warning",
    )
    alert = CollapseAlert(
        alert_id="alert-001",
        snapshot_id="snap-gen3",
        severity="high",
        signal_name="synthetic_probability",
        observed_value=0.81,
        threshold=0.70,
        message="Synthetic contamination exceeded early-warning threshold.",
    )
    radar_report = RadarReport(
        run_id="run-20261206",
        generated_at=now,
        snapshots=[snap_report],
        alerts=[alert],
        overall_status="warning",
    )
    quarantine_result = QuarantineResult(
        snapshot_id="snap-gen3",
        input_rows=50_000,
        kept_rows=41_000,
        quarantined_rows=9_000,
        output_path="data/quarantined/gen3_clean.parquet",
        quarantine_path="data/quarantined/gen3_quarantined.parquet",
    )

    assert SnapshotMeta.model_validate_json(meta.model_dump_json()) == meta
    assert RotSignals.model_validate_json(signals.model_dump_json()) == signals
    assert SnapshotReport.model_validate_json(snap_report.model_dump_json()) == snap_report
    assert CollapseAlert.model_validate_json(alert.model_dump_json()) == alert
    assert RadarReport.model_validate_json(radar_report.model_dump_json()) == radar_report
    assert (
        QuarantineResult.model_validate_json(quarantine_result.model_dump_json())
        == quarantine_result
    )
