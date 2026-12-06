"""FastAPI backend server for CollapseRadar."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from collapseradar import __version__
from collapseradar.detectors import analyze_snapshot
from collapseradar.forecaster import evaluate_timeline
from collapseradar.generator import DEFAULT_ROT_SCHEDULE, generate_rot_dataset
from collapseradar.ingest import discover_snapshots
from collapseradar.models import DatasetManifest, QuarantineResult, RadarReport, SnapshotSignals
from collapseradar.quarantine import quarantine_dataset

_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".parquet", ".jsonl", ".csv"})
_DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)
_CHUNK_SIZE = 1024 * 1024


def _is_low_memory() -> bool:
    return os.getenv("COLLAPSERADAR_LOW_MEMORY", "").strip().lower() in {"1", "true", "yes"}


def _allowed_origins() -> list[str]:
    origins: list[str] = list(_DEFAULT_CORS_ORIGINS)
    raw = os.getenv("COLLAPSERADAR_ALLOWED_ORIGINS", "")
    for item in raw.split(","):
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned not in origins:
            origins.append(cleaned)
    return origins


def _run_blind_pipeline(
    manifest: DatasetManifest,
    run_id: str | None = None,
) -> RadarReport:
    signals: list[SnapshotSignals] = []
    baseline_rare_count: int | None = None
    for snap in manifest.snapshots:
        sig = analyze_snapshot(
            snap,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
            baseline_rare_token_count=baseline_rare_count,
        )
        if baseline_rare_count is None:
            baseline_rare_count = sig.tail_loss.rare_token_count
        signals.append(sig)
    return evaluate_timeline(manifest, signals, run_id=run_id)


def _sanitize_filename(raw_name: str | None, fallback_idx: int) -> str:
    candidate = Path(raw_name or "").name.strip()
    if not candidate or candidate in {".", ".."}:
        raise HTTPException(status_code=400, detail=f"Invalid filename at index {fallback_idx}.")
    if any(sep in candidate for sep in ("/", "\\", "\x00")):
        raise HTTPException(status_code=400, detail=f"Unsafe filename: {candidate}")
    suffix = Path(candidate).suffix.lower()
    if suffix not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file extension '{suffix}' for '{candidate}'. "
                "Allowed: .parquet, .jsonl, .csv."
            ),
        )
    return candidate


@dataclass
class _SessionRecord:
    session_id: str
    root_dir: Path
    input_dir: Path
    text_column: str
    category_column: str | None
    report: RadarReport
    is_demo: bool = False
    clean_parquet_path: Path | None = None


class HealthResponse(BaseModel):
    """Health check payload."""

    model_config = ConfigDict(extra="forbid")

    status: str
    version: str
    low_memory: bool


class ScanResponse(BaseModel):
    """Response payload for demo, scan, and simulate endpoints."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    report: RadarReport


class SimulateRequest(BaseModel):
    """Input configuration for interactive synthetic-rot simulation."""

    model_config = ConfigDict(extra="forbid")

    rows_per_snapshot: int = Field(default=5_000, ge=1)
    rot_schedule: list[float] = Field(default_factory=lambda: list(DEFAULT_ROT_SCHEDULE))
    seed: int = Field(default=42)


class QuarantineRequest(BaseModel):
    """Request payload for running quarantine on an active session."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(..., min_length=1)
    dedup_hamming: int = Field(default=4, ge=0, le=64)


class QuarantineResponse(QuarantineResult):
    """Quarantine summary plus download URL for clean.parquet."""

    download_url: str


class _SessionManager:
    """Thread-safe bounded temp-session manager with LRU eviction."""

    def __init__(self, low_memory: bool) -> None:
        self.low_memory = low_memory
        self.max_sessions = 2 if low_memory else 16
        self.max_upload_bytes = 10 * 1024 * 1024 if low_memory else 250 * 1024 * 1024
        self.max_sim_rows = 10_000 if low_memory else 100_000
        self.demo_rows_per_snapshot = 8_000 if low_memory else 20_000
        self.temp_root = Path(tempfile.mkdtemp(prefix="collapseradar_srv_"))
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, _SessionRecord] = OrderedDict()
        self._demo_session_id: str | None = None

    def new_session_dir(self, prefix: str) -> tuple[str, Path, Path]:
        session_id = f"{prefix}-{uuid4().hex[:12]}"
        session_root = self.temp_root / session_id
        input_dir = session_root / "input"
        input_dir.mkdir(parents=True, exist_ok=True)
        return session_id, session_root, input_dir

    def store(self, record: _SessionRecord) -> None:
        with self._lock:
            self._sessions[record.session_id] = record
            self._sessions.move_to_end(record.session_id)
            if record.is_demo:
                self._demo_session_id = record.session_id
            self._evict_if_needed_locked()

    def _evict_if_needed_locked(self) -> None:
        non_demo_keys = [sid for sid, rec in self._sessions.items() if not rec.is_demo]
        while len(self._sessions) > self.max_sessions and non_demo_keys:
            victim_id = non_demo_keys.pop(0)
            victim = self._sessions.pop(victim_id, None)
            if victim is not None:
                shutil.rmtree(victim.root_dir, ignore_errors=True)

    def get(self, session_id: str) -> _SessionRecord:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
            self._sessions.move_to_end(session_id)
            return rec

    def get_or_create_demo(self) -> _SessionRecord:
        with self._lock:
            if self._demo_session_id is not None and self._demo_session_id in self._sessions:
                rec = self._sessions[self._demo_session_id]
                self._sessions.move_to_end(rec.session_id)
                return rec

        session_id, session_root, input_dir = self.new_session_dir("demo")
        try:
            manifest = generate_rot_dataset(
                output_dir=input_dir,
                rows_per_snapshot=self.demo_rows_per_snapshot,
                snapshots=6,
                seed=42,
            )
            report = _run_blind_pipeline(manifest, run_id=session_id)
        except Exception:
            shutil.rmtree(session_root, ignore_errors=True)
            raise

        rec = _SessionRecord(
            session_id=session_id,
            root_dir=session_root,
            input_dir=input_dir,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
            report=report,
            is_demo=True,
        )
        self.store(rec)
        return rec

    def set_clean_path(self, session_id: str, clean_path: Path) -> None:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is not None:
                rec.clean_parquet_path = clean_path

    def cleanup_all(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._demo_session_id = None
        shutil.rmtree(self.temp_root, ignore_errors=True)


def create_app() -> FastAPI:
    """Create and configure the CollapseRadar FastAPI application."""
    low_memory = _is_low_memory()
    manager = _SessionManager(low_memory=low_memory)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            manager.cleanup_all()

    api = FastAPI(
        title="CollapseRadar API",
        version=__version__,
        description="Offline Big Data synthetic-rot and model-collapse early-warning API.",
        lifespan=lifespan,
    )

    api.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, low_memory=manager.low_memory)

    @api.get("/api/demo", response_model=ScanResponse)
    def get_demo() -> ScanResponse:
        rec = manager.get_or_create_demo()
        return ScanResponse(session_id=rec.session_id, report=rec.report)

    @api.post("/api/scan", response_model=ScanResponse)
    async def scan_upload(
        files: list[UploadFile] = File(...),  # noqa: B008
        text_column: str | None = Form(default=None),
        category_column: str | None = Form(default=None),
    ) -> ScanResponse:
        if not 1 <= len(files) <= 12:
            raise HTTPException(
                status_code=400,
                detail=f"Expected 1 to 12 files, received {len(files)}.",
            )

        session_id, session_root, input_dir = manager.new_session_dir("scan")
        resolved_input_dir = input_dir.resolve()
        total_bytes = 0
        used_names: set[str] = set()

        try:
            for idx, upload in enumerate(files):
                safe_name = _sanitize_filename(upload.filename, idx)
                if safe_name in used_names:
                    stem = Path(safe_name).stem
                    suffix = Path(safe_name).suffix
                    safe_name = f"{stem}_{idx}{suffix}"
                used_names.add(safe_name)

                dest = (resolved_input_dir / safe_name).resolve()
                if not dest.is_relative_to(resolved_input_dir):
                    raise HTTPException(status_code=400, detail="Invalid upload path.")

                with dest.open("wb") as out_fh:
                    while True:
                        chunk = await upload.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > manager.max_upload_bytes:
                            raise HTTPException(
                                status_code=413,
                                detail=(
                                    f"Upload exceeds limit of "
                                    f"{manager.max_upload_bytes // (1024 * 1024)} MB."
                                ),
                            )
                        out_fh.write(chunk)
                await upload.close()

            manifest = discover_snapshots(
                resolved_input_dir,
                text_column=text_column.strip() if text_column and text_column.strip() else None,
                category_column=(
                    category_column.strip() if category_column and category_column.strip() else None
                ),
            )
            report = _run_blind_pipeline(manifest, run_id=session_id)
        except HTTPException:
            shutil.rmtree(session_root, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(session_root, ignore_errors=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        manager.store(
            _SessionRecord(
                session_id=session_id,
                root_dir=session_root,
                input_dir=resolved_input_dir,
                text_column=manifest.text_column,
                category_column=manifest.category_column,
                report=report,
            )
        )
        return ScanResponse(session_id=session_id, report=report)

    @api.post("/api/simulate", response_model=ScanResponse)
    def simulate_rot(payload: SimulateRequest) -> ScanResponse:
        if not 1 <= len(payload.rot_schedule) <= 12:
            raise HTTPException(
                status_code=400,
                detail="rot_schedule must contain between 1 and 12 snapshots.",
            )

        clamped_rows = max(100, min(payload.rows_per_snapshot, manager.max_sim_rows))
        clamped_schedule = [min(1.0, max(0.0, float(rate))) for rate in payload.rot_schedule]

        session_id, session_root, input_dir = manager.new_session_dir("sim")
        try:
            manifest = generate_rot_dataset(
                output_dir=input_dir,
                rows_per_snapshot=clamped_rows,
                snapshots=len(clamped_schedule),
                seed=payload.seed,
                rot_schedule=clamped_schedule,
            )
            report = _run_blind_pipeline(manifest, run_id=session_id)
        except Exception as exc:
            shutil.rmtree(session_root, ignore_errors=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        manager.store(
            _SessionRecord(
                session_id=session_id,
                root_dir=session_root,
                input_dir=input_dir,
                text_column=manifest.text_column,
                category_column=manifest.category_column,
                report=report,
            )
        )
        return ScanResponse(session_id=session_id, report=report)

    @api.post("/api/quarantine", response_model=QuarantineResponse)
    def run_quarantine(payload: QuarantineRequest) -> QuarantineResponse:
        rec = manager.get(payload.session_id)
        quarantine_dir = rec.root_dir / "quarantined"
        result = quarantine_dataset(
            input_path=rec.input_dir,
            output_dir=quarantine_dir,
            dedup_hamming=payload.dedup_hamming,
            text_column=rec.text_column,
            category_column=rec.category_column,
        )
        clean_path = Path(result.output_path)
        manager.set_clean_path(rec.session_id, clean_path)
        return QuarantineResponse(
            **result.model_dump(),
            download_url=f"/api/quarantine/{rec.session_id}/download",
        )

    @api.get("/api/quarantine/{session_id}/download")
    def download_quarantined_clean(session_id: str) -> FileResponse:
        rec = manager.get(session_id)
        if rec.clean_parquet_path is None or not rec.clean_parquet_path.is_file():
            raise HTTPException(
                status_code=404,
                detail=f"No quarantined clean.parquet artifact found for session '{session_id}'.",
            )
        return FileResponse(
            path=rec.clean_parquet_path,
            media_type="application/octet-stream",
            filename="collapseradar_clean.parquet",
        )

    return api


app = create_app()
