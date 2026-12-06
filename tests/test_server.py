"""Tests for CollapseRadar FastAPI backend server, forecaster, and quarantine."""

from __future__ import annotations

import io
from pathlib import Path

import polars as pl
import pytest
from fastapi.testclient import TestClient

from collapseradar import __version__
from collapseradar.generator import generate_rot_dataset
from collapseradar.models import QuarantineResult, RadarReport
from collapseradar.server import create_app


def test_health_and_cors() -> None:
    """GET /api/health returns version, low_memory flag, and localhost CORS headers."""
    with TestClient(create_app()) as client:
        resp = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok", "version": __version__, "low_memory": False}
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_demo_endpoint_cached() -> None:
    """GET /api/demo lazily builds and caches the 6-snapshot demo RadarReport."""
    with TestClient(create_app()) as client:
        r1 = client.get("/api/demo")
        assert r1.status_code == 200
        payload1 = r1.json()
        report = RadarReport.model_validate(payload1["report"])
        assert len(report.snapshots) == 6
        assert len(report.snapshot_signals) == 6
        assert report.snapshots[0].rot_score < report.snapshots[-1].rot_score
        assert report.overall_status in {"warning", "critical"}
        assert len(report.alerts) >= 1

        r2 = client.get("/api/demo")
        assert r2.status_code == 200
        assert r2.json()["session_id"] == payload1["session_id"]


def test_simulate_quarantine_and_download() -> None:
    """POST /api/simulate -> POST /api/quarantine -> GET download streams valid Parquet."""
    with TestClient(create_app()) as client:
        sim_resp = client.post(
            "/api/simulate",
            json={
                "rows_per_snapshot": 1_000,
                "rot_schedule": [0.0, 0.25, 0.60],
                "seed": 123,
            },
        )
        assert sim_resp.status_code == 200
        sim_data = sim_resp.json()
        session_id = sim_data["session_id"]
        report = RadarReport.model_validate(sim_data["report"])
        assert len(report.snapshots) == 3
        assert report.snapshots[0].rot_score < report.snapshots[-1].rot_score

        quar_resp = client.post(
            "/api/quarantine",
            json={"session_id": session_id, "dedup_hamming": 4},
        )
        assert quar_resp.status_code == 200
        quar_json = quar_resp.json()
        download_url = quar_json.pop("download_url")
        quar_result = QuarantineResult.model_validate(quar_json)
        assert quar_result.input_rows == 3_000
        assert quar_result.kept_rows + quar_result.quarantined_rows == 3_000
        assert quar_result.quarantined_rows > 0
        assert download_url == f"/api/quarantine/{session_id}/download"

        dl_resp = client.get(download_url)
        assert dl_resp.status_code == 200
        assert dl_resp.headers["content-type"] == "application/octet-stream"
        assert 'filename="collapseradar_clean.parquet"' in dl_resp.headers.get(
            "content-disposition", ""
        )
        cleaned_df = pl.read_parquet(io.BytesIO(dl_resp.content))
        assert cleaned_df.height == quar_result.kept_rows


def test_scan_upload_two_parquet_files(tmp_path: Path) -> None:
    """POST /api/scan accepts multipart Parquet files and runs blind detection."""
    src_dir = tmp_path / "upload_src"
    generate_rot_dataset(
        output_dir=src_dir,
        rows_per_snapshot=600,
        snapshots=2,
        seed=9,
        rot_schedule=[0.0, 0.55],
    )
    f1 = src_dir / "2026-01.parquet"
    f2 = src_dir / "2026-02.parquet"

    with TestClient(create_app()) as client:
        with f1.open("rb") as fh1, f2.open("rb") as fh2:
            resp = client.post(
                "/api/scan",
                files=[
                    ("files", ("2026-01.parquet", fh1, "application/octet-stream")),
                    ("files", ("2026-02.parquet", fh2, "application/octet-stream")),
                ],
                data={"text_column": "text", "category_column": "category"},
            )
        assert resp.status_code == 200
        data = resp.json()
        report = RadarReport.model_validate(data["report"])
        assert len(report.snapshots) == 2
        assert report.snapshots[0].meta.row_count == 600
        assert report.snapshots[1].meta.row_count == 600
        assert report.snapshots[1].rot_score > report.snapshots[0].rot_score

        # Reject unsupported extension cleanly
        bad_resp = client.post(
            "/api/scan",
            files=[("files", ("evil.exe", io.BytesIO(b"MZ"), "application/octet-stream"))],
        )
        assert bad_resp.status_code == 400


def test_low_memory_mode_and_custom_cors(monkeypatch: pytest.MonkeyPatch) -> None:
    """COLLAPSERADAR_LOW_MEMORY=1 enforces upload limit, session cap, and CORS env."""
    monkeypatch.setenv("COLLAPSERADAR_LOW_MEMORY", "1")
    monkeypatch.setenv("COLLAPSERADAR_ALLOWED_ORIGINS", "https://collapseradar.example.com")

    with TestClient(create_app()) as client:
        health = client.get(
            "/api/health",
            headers={"Origin": "https://collapseradar.example.com"},
        )
        assert health.status_code == 200
        assert health.json()["low_memory"] is True
        assert (
            health.headers.get("access-control-allow-origin") == "https://collapseradar.example.com"
        )

        # Exceed 10 MB upload cap in low-memory mode
        oversized = io.BytesIO(b"0" * (10 * 1024 * 1024 + 64))
        upload_resp = client.post(
            "/api/scan",
            files=[("files", ("huge.parquet", oversized, "application/octet-stream"))],
        )
        assert upload_resp.status_code == 413
