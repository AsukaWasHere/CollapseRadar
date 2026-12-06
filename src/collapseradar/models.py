"""Typed Pydantic v2 data models for CollapseRadar."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SnapshotMeta(BaseModel):
    """Metadata describing an ingested dataset snapshot."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(..., min_length=1)
    source_path: str = Field(..., min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    row_count: int = Field(..., ge=0)
    byte_size: int = Field(..., ge=0)
    generation: int = Field(default=0, ge=0)


class SnapshotSource(BaseModel):
    """Out-of-core metadata for a discovered dataset snapshot."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(..., min_length=1)
    source_path: str = Field(..., min_length=1)
    file_format: Literal["parquet", "jsonl", "csv"]
    partition_column: str | None = None
    partition_value: str | None = None
    row_count: int = Field(..., ge=0)
    file_size_bytes: int = Field(..., ge=0)
    null_text_count: int = Field(..., ge=0)
    avg_char_len: float = Field(..., ge=0.0)
    column_schema: dict[str, str] = Field(default_factory=dict)
    ground_truth_rot_rate: float | None = Field(default=None, ge=0.0, le=1.0)


class DatasetManifest(BaseModel):
    """Manifest of discovered multi-snapshot dataset sources."""

    model_config = ConfigDict(extra="forbid")

    input_path: str = Field(..., min_length=1)
    text_column: str = Field(..., min_length=1)
    category_column: str | None = None
    snapshots: list[SnapshotSource] = Field(default_factory=list)
    total_rows: int = Field(..., ge=0)
    total_size_bytes: int = Field(..., ge=0)


class ZipfPoint(BaseModel):
    """Single point on a rank-probability Zipf curve."""

    model_config = ConfigDict(extra="forbid")

    rank: int = Field(..., ge=1)
    probability: float = Field(..., ge=0.0)


class TailLossResult(BaseModel):
    """Vocabulary entropy, rare-token survival, and Zipf power-law metrics."""

    model_config = ConfigDict(extra="forbid")

    token_entropy_bits: float = Field(..., ge=0.0)
    type_token_ratio: float = Field(..., ge=0.0, le=1.0)
    rare_token_share: float = Field(..., ge=0.0, le=1.0)
    rare_token_survival_ratio: float = Field(..., ge=0.0)
    rare_token_count: int = Field(..., ge=0)
    category_entropy_bits: float | None = Field(default=None, ge=0.0)
    active_category_count: int | None = Field(default=None, ge=0)
    zipf_slope: float
    vocab_size: int = Field(..., ge=0)
    total_tokens: int = Field(..., ge=0)
    zipf_curve: list[ZipfPoint] = Field(default_factory=list)
    duration_ms: float = Field(..., ge=0.0)


class DuplicateClusterSample(BaseModel):
    """Sample near-duplicate cluster extracted for UI inspection."""

    model_config = ConfigDict(extra="forbid")

    cluster_id: int = Field(..., ge=0)
    cluster_size: int = Field(..., ge=2)
    estimated_hamming: int = Field(..., ge=0, le=64)
    representative_text: str
    near_duplicate_text: str


class NearDupesResult(BaseModel):
    """Exact and SimHash LSH near-duplicate metrics for a snapshot."""

    model_config = ConfigDict(extra="forbid")

    total_rows: int = Field(..., ge=0)
    analyzed_rows: int = Field(..., ge=0)
    sampled: bool
    exact_dup_rate: float = Field(..., ge=0.0, le=1.0)
    near_dup_rate: float = Field(..., ge=0.0, le=1.0)
    cluster_count: int = Field(..., ge=0)
    largest_cluster_size: int = Field(..., ge=0)
    top_clusters: list[DuplicateClusterSample] = Field(default_factory=list)
    duration_ms: float = Field(..., ge=0.0)


class CompressibilityResult(BaseModel):
    """Zstd block compression ratio metrics measuring algorithmic repetitiveness."""

    model_config = ConfigDict(extra="forbid")

    mean_compression_ratio: float = Field(..., ge=0.0)
    p90_compression_ratio: float = Field(..., ge=0.0)
    bytes_per_char: float = Field(..., ge=0.0)
    blocks_measured: int = Field(..., ge=0)
    duration_ms: float = Field(..., ge=0.0)


class SemanticSpreadResult(BaseModel):
    """Feature-projection semantic diversity and effective-rank metrics."""

    model_config = ConfigDict(extra="forbid")

    sample_size: int = Field(..., ge=0)
    mean_pairwise_cosine_dist: float = Field(..., ge=0.0)
    top5_pca_variance_ratio: float = Field(..., ge=0.0, le=1.0)
    effective_rank: float = Field(..., ge=0.0)
    embedding_dim: int = Field(..., ge=1)
    duration_ms: float = Field(..., ge=0.0)


class SnapshotSignals(BaseModel):
    """Combined 4-detector output signals for a single snapshot."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(..., min_length=1)
    row_count: int = Field(..., ge=0)
    tail_loss: TailLossResult
    near_dupes: NearDupesResult
    compressibility: CompressibilityResult
    semantic_spread: SemanticSpreadResult
    total_duration_ms: float = Field(..., ge=0.0)


class RotSignals(BaseModel):
    """Quantitative synthetic-rot and diversity-collapse signals for a snapshot."""

    model_config = ConfigDict(extra="forbid")

    lexical_diversity: float = Field(..., ge=0.0, le=1.0)
    duplicate_rate: float = Field(..., ge=0.0, le=1.0)
    compression_ratio: float = Field(..., gt=0.0)
    tail_entropy_drop: float = Field(..., ge=0.0)
    synthetic_probability: float = Field(..., ge=0.0, le=1.0)


class SnapshotReport(BaseModel):
    """Analysis report for a single dataset snapshot."""

    model_config = ConfigDict(extra="forbid")

    meta: SnapshotMeta
    signals: RotSignals
    rot_score: float = Field(..., ge=0.0, le=1.0)
    status: Literal["healthy", "warning", "critical"]


class CollapseAlert(BaseModel):
    """Early-warning alert triggered when model-collapse thresholds are exceeded."""

    model_config = ConfigDict(extra="forbid")

    alert_id: str = Field(..., min_length=1)
    snapshot_id: str = Field(..., min_length=1)
    severity: Literal["low", "medium", "high", "critical"]
    signal_name: str = Field(..., min_length=1)
    observed_value: float
    threshold: float
    message: str = Field(..., min_length=1)


class RadarReport(BaseModel):
    """Top-level CollapseRadar scan report across one or more snapshots."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(..., min_length=1)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    snapshots: list[SnapshotReport] = Field(default_factory=list)
    alerts: list[CollapseAlert] = Field(default_factory=list)
    overall_status: Literal["healthy", "warning", "critical"]
    snapshot_signals: list[SnapshotSignals] = Field(default_factory=list)


class QuarantineResult(BaseModel):
    """Summary of records quarantined from a contaminated dataset snapshot."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(..., min_length=1)
    input_rows: int = Field(..., ge=0)
    kept_rows: int = Field(..., ge=0)
    quarantined_rows: int = Field(..., ge=0)
    output_path: str = Field(..., min_length=1)
    quarantine_path: str = Field(..., min_length=1)
