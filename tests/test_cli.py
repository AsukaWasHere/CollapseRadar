"""Tests for CollapseRadar Typer CLI commands (generate-demo, scan, quarantine)."""

from __future__ import annotations

from pathlib import Path

import polars as pl
from typer.testing import CliRunner

from collapseradar.cli import app
from collapseradar.models import RadarReport

runner = CliRunner()


def test_cli_generate_demo_scan_and_quarantine_end_to_end(tmp_path: Path) -> None:
    """CLI generate-demo -> scan (--output & --min-health) -> quarantine runs end-to-end."""
    demo_dir = tmp_path / "demo_data"
    report_path = tmp_path / "reports" / "radar_report.json"
    quar_dir = tmp_path / "quarantined_out"

    # 1. generate-demo
    gen_res = runner.invoke(
        app,
        [
            "generate-demo",
            "--out",
            str(demo_dir),
            "--rows-per-snapshot",
            "600",
            "--snapshots",
            "4",
            "--seed",
            "42",
        ],
    )
    assert gen_res.exit_code == 0
    assert (demo_dir / "2026-01.parquet").is_file()
    assert (demo_dir / "2026-04.parquet").is_file()

    # 2. scan with --output
    scan_res = runner.invoke(
        app,
        [
            "scan",
            str(demo_dir),
            "--output",
            str(report_path),
            "--text-column",
            "text",
        ],
    )
    assert scan_res.exit_code == 0
    assert "Drift Velocity" in scan_res.stdout
    assert report_path.is_file()

    parsed = RadarReport.model_validate_json(report_path.read_text(encoding="utf-8"))
    assert len(parsed.snapshots) == 4
    assert len(parsed.snapshot_signals) == 4

    # 3. scan with strict --min-health gate triggering exit code 3
    fail_gate = runner.invoke(
        app,
        [
            "scan",
            str(demo_dir),
            "--min-health",
            "99.9",
        ],
    )
    assert fail_gate.exit_code == 3
    assert "Quality gate failed" in fail_gate.stdout

    # 4. scan passing --min-health 0
    pass_gate = runner.invoke(
        app,
        [
            "scan",
            str(demo_dir),
            "--min-health",
            "0",
        ],
    )
    assert pass_gate.exit_code == 0

    # 5. quarantine
    quar_res = runner.invoke(
        app,
        [
            "quarantine",
            str(demo_dir),
            "--out",
            str(quar_dir),
            "--dedup-hamming",
            "4",
            "--text-column",
            "text",
        ],
    )
    assert quar_res.exit_code == 0
    assert "Quarantine complete" in quar_res.stdout
    clean_file = quar_dir / "clean.parquet"
    quar_file = quar_dir / "quarantined.parquet"
    assert clean_file.is_file()
    assert quar_file.is_file()

    kept_n = pl.read_parquet(clean_file).height
    quar_n = pl.read_parquet(quar_file).height
    assert kept_n + quar_n == 2_400
    assert quar_n > 0


def test_cli_scan_missing_path_exits_nonzero(tmp_path: Path) -> None:
    """Scanning a missing path prints an error and exits with code 1."""
    missing = tmp_path / "does_not_exist"
    res = runner.invoke(app, ["scan", str(missing)])
    assert res.exit_code == 1
    assert "Scan error" in res.stdout


def test_cli_has_no_unimplemented_stubs() -> None:
    """Ensure cli.py has no remaining Not implemented yet placeholders."""
    cli_source = Path("src/collapseradar/cli.py").read_text(encoding="utf-8")
    assert "Not implemented yet" not in cli_source
