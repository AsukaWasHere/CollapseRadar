"""Deterministic, vectorized synthetic-rot multi-snapshot dataset generator."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import polars as pl
from numpy.typing import NDArray

from collapseradar.ingest import discover_snapshots
from collapseradar.models import DatasetManifest

DEFAULT_ROT_SCHEDULE: tuple[float, ...] = (0.0, 0.05, 0.14, 0.28, 0.45, 0.62)

HEAD_TOPICS: tuple[str, ...] = (
    "cloud-compute",
    "api-gateway",
    "auth-tokens",
    "billing-sync",
    "query-engine",
    "storage-bucket",
    "edge-cache",
    "worker-queue",
)

TAIL_TOPICS: tuple[str, ...] = (
    "wasm-sandbox",
    "gpu-nvlink",
    "raft-quorum",
    "arrow-flight",
    "zstd-dict",
    "ebpf-xdp",
    "cdc-debezium",
    "simd-avx512",
    "duckdb-spill",
    "parquet-bloom",
    "tls-ech",
    "grpc-h3",
    "otel-spans",
    "vector-hnsw",
    "crdt-lww",
    "nvme-zns",
    "numa-pinning",
    "tokio-uring",
    "llvm-pgo",
    "rust-miri",
    "k8s-cilium",
    "oidc-pkce",
    "spiffe-svid",
    "wal-fsync",
    "mvcc-vacuum",
    "lz4-frame",
    "cgroups-v2",
    "seccomp-bpf",
    "iceberg-compaction",
    "delta-zorder",
    "clickhouse-mergetree",
    "trino-spill",
    "polars-streaming",
    "cuda-graphs",
)

ALL_TOPICS: tuple[str, ...] = HEAD_TOPICS + TAIL_TOPICS

_ORGANIC_OPENERS: tuple[str, ...] = (
    "Ticket escalated after canary rollout",
    "On-call incident review noted regression",
    "Customer telemetry snapshot reported anomaly",
    "Nightly benchmark sweep captured variance",
    "Production profiler isolated bottleneck",
    "Field engineer reproduced stall",
    "Chaos drill uncovered race condition",
    "Canary shard diagnostics flagged spike",
    "Post-deploy audit measured drift",
    "Support escalation attached trace",
    "Load-test runner logged timeout",
    "Kernel perf trace caught contention",
    "Shadow traffic replay detected mismatch",
    "Regional failover test revealed skew",
    "Batch compaction job surfaced corruption",
    "Continuous fuzzing run triggered panic",
)

_ORGANIC_SYMPTOMS: tuple[str, ...] = (
    "p99 tail latency jumped after dictionary reload",
    "zero-copy buffer pool exhausted under bursty writes",
    "checksum verification retried across three replicas",
    "descriptor table overflowed during concurrent handshakes",
    "backpressure stalled downstream consumer partition",
    "page cache eviction spiked while scanning cold segments",
    "clock skew invalidated short-lived bearer leases",
    "lock-free ring buffer wrapped under NUMA imbalance",
    "predicate pushdown skipped sparse bloom filter blocks",
    "connection multiplexer leaked half-open streams",
    "arena allocator retained fragmentation across epochs",
    "rebalance storm triggered duplicate webhook deliveries",
    "snapshot isolation aborted long analytical cursor",
    "TLS session ticket rotation dropped mobile clients",
    "vectorized hash probe collided on skewed tenant keys",
    "write-ahead log fsync stalled on shared NVMe namespace",
    "columnar dictionary overflow forced fallback encoding",
    "gossip heartbeat missed quorum threshold during GC pause",
    "adaptive batch sizer oscillated between micro-batches",
    "unaligned SIMD load faulted on truncated frame tail",
)

_ORGANIC_ACTIONS: tuple[str, ...] = (
    "mitigated by pinning worker affinity and capping batch bytes",
    "resolved after tightening watermark bounds and draining queue",
    "bypassed via fallback codec while patch awaits verification",
    "stabilized once connection idle timeout dropped below threshold",
    "contained by splitting hot shard range across secondary nodes",
    "confirmed fixed in staging with deterministic replay harness",
    "tracked for upstream patch with explicit memory ceiling",
    "isolated to single availability zone after DNS weight shift",
    "cleared by compacting stale tombstones and rebuilding index",
    "remediated through exponential jitter on retry loop",
    "verified clean across 48-hour soak test without regressions",
    "documented in runbook with automated circuit-breaker guard",
)

_ORGANIC_REGIONS: tuple[str, ...] = (
    "us-east-1",
    "eu-central-1",
    "ap-south-1",
    "us-west-2",
    "eu-west-1",
    "ap-northeast-1",
    "sa-east-1",
    "ca-central-1",
)

_ROT_FILLERS: tuple[str, ...] = (
    "It is important to note that",
    "Overall, this evaluation shows that",
    "In summary, the observed workflow indicates that",
    "Generally speaking, our assessment confirms that",
)

_ROT_BODIES: tuple[str, ...] = (
    "the platform delivers consistent performance and reliable operational outcomes",
    "system efficiency remains strong across standard workloads and typical scenarios",
    "automated workflows continue to provide seamless integration and scalable value",
    "modern infrastructure ensures dependable throughput and streamlined execution",
    "key metrics demonstrate balanced stability and positive user satisfaction",
    "core services maintain predictable latency and effective resource utilization",
)

_ROT_SWAPS: tuple[str, ...] = (
    "consistently",
    "generally",
    "notably",
    "effectively",
)

_ROT_CLOSERS: tuple[str, ...] = (
    "Additionally, these findings highlight valuable opportunities for ongoing optimization.",
    "Furthermore, continued monitoring supports long-term reliability and steady growth.",
    "Ultimately, adopting best practices reinforces robust and sustainable operations.",
)


def _resolve_rot_schedule(snapshots: int, rot_schedule: Sequence[float] | None) -> list[float]:
    if snapshots <= 0:
        raise ValueError(f"snapshots must be positive, got {snapshots}")

    if rot_schedule is None:
        if snapshots <= len(DEFAULT_ROT_SCHEDULE):
            return list(DEFAULT_ROT_SCHEDULE[:snapshots])
        extra = np.linspace(
            DEFAULT_ROT_SCHEDULE[-1],
            0.78,
            num=snapshots - len(DEFAULT_ROT_SCHEDULE) + 1,
        )[1:]
        return [*DEFAULT_ROT_SCHEDULE, *(round(float(x), 4) for x in extra)]

    if len(rot_schedule) != snapshots:
        raise ValueError(
            f"rot_schedule length ({len(rot_schedule)}) must match snapshots ({snapshots})."
        )
    schedule = [float(rate) for rate in rot_schedule]
    for rate in schedule:
        if not 0.0 <= rate <= 1.0:
            raise ValueError(f"Each rot_schedule value must be in [0.0, 1.0], got {rate}")
    return schedule


def _zipf_topic_probs(num_topics: int, exponent: float = 1.45) -> NDArray[np.float64]:
    ranks = np.arange(1, num_topics + 1, dtype=np.float64)
    weights: NDArray[np.float64] = np.power(ranks, -exponent)
    probs: NDArray[np.float64] = weights / weights.sum()
    return probs


def _sample_vocab_series(
    vocab: tuple[str, ...],
    indices: NDArray[np.intp],
    name: str,
) -> pl.Series:
    arr = np.asarray(vocab, dtype=object)
    return pl.Series(name, arr[indices].tolist(), dtype=pl.String)


def _build_organic_frame(
    n_rows: int,
    snapshot_id: str,
    rng: np.random.Generator,
    topic_probs: NDArray[np.float64],
) -> pl.DataFrame:
    if n_rows == 0:
        return pl.DataFrame(
            schema={
                "snapshot_id": pl.String,
                "category": pl.String,
                "text": pl.String,
                "is_synthetic_ground_truth": pl.Boolean,
            }
        )

    topic_idx = rng.choice(len(ALL_TOPICS), size=n_rows, p=topic_probs)
    opener_idx = rng.integers(0, len(_ORGANIC_OPENERS), size=n_rows)
    symptom_idx = rng.integers(0, len(_ORGANIC_SYMPTOMS), size=n_rows)
    action_idx = rng.integers(0, len(_ORGANIC_ACTIONS), size=n_rows)
    region_idx = rng.integers(0, len(_ORGANIC_REGIONS), size=n_rows)
    template_idx = rng.integers(0, 4, size=n_rows)

    ticket_ids = rng.integers(10_000, 99_999, size=n_rows)
    err_codes = rng.integers(100, 999, size=n_rows)
    latencies = rng.integers(12, 4_850, size=n_rows)
    builds = rng.integers(100, 999, size=n_rows)

    df = pl.DataFrame(
        {
            "snapshot_id": pl.Series("snapshot_id", [snapshot_id] * n_rows, dtype=pl.String),
            "category": _sample_vocab_series(ALL_TOPICS, topic_idx, "category"),
            "opener": _sample_vocab_series(_ORGANIC_OPENERS, opener_idx, "opener"),
            "symptom": _sample_vocab_series(_ORGANIC_SYMPTOMS, symptom_idx, "symptom"),
            "action": _sample_vocab_series(_ORGANIC_ACTIONS, action_idx, "action"),
            "region": _sample_vocab_series(_ORGANIC_REGIONS, region_idx, "region"),
            "template_id": pl.Series("template_id", template_idx, dtype=pl.Int8),
            "ticket_id": pl.Series("ticket_id", ticket_ids, dtype=pl.Int32),
            "err_code": pl.Series("err_code", err_codes, dtype=pl.Int32),
            "latency_ms": pl.Series("latency_ms", latencies, dtype=pl.Int32),
            "build_num": pl.Series("build_num", builds, dtype=pl.Int32),
        }
    )

    t0 = pl.concat_str(
        [
            pl.lit("["),
            pl.col("region"),
            pl.lit(" #"),
            pl.col("ticket_id").cast(pl.String),
            pl.lit("] "),
            pl.col("opener"),
            pl.lit(" in "),
            pl.col("category"),
            pl.lit(": "),
            pl.col("symptom"),
            pl.lit(" (E-"),
            pl.col("err_code").cast(pl.String),
            pl.lit(", "),
            pl.col("latency_ms").cast(pl.String),
            pl.lit("ms); "),
            pl.col("action"),
            pl.lit("."),
        ]
    )
    t1 = pl.concat_str(
        [
            pl.col("opener"),
            pl.lit(" on build 2026."),
            pl.col("build_num").cast(pl.String),
            pl.lit(" for "),
            pl.col("category"),
            pl.lit(" ("),
            pl.col("region"),
            pl.lit(") where "),
            pl.col("symptom"),
            pl.lit(" at "),
            pl.col("latency_ms").cast(pl.String),
            pl.lit("ms; "),
            pl.col("action"),
            pl.lit("."),
        ]
    )
    t2 = pl.concat_str(
        [
            pl.lit("Module="),
            pl.col("category"),
            pl.lit(" code=E-"),
            pl.col("err_code").cast(pl.String),
            pl.lit(" ref="),
            pl.col("ticket_id").cast(pl.String),
            pl.lit(": "),
            pl.col("symptom"),
            pl.lit(". "),
            pl.col("opener"),
            pl.lit(" in "),
            pl.col("region"),
            pl.lit("; "),
            pl.col("action"),
            pl.lit("."),
        ]
    )
    t3 = pl.concat_str(
        [
            pl.lit("Observed "),
            pl.col("latency_ms").cast(pl.String),
            pl.lit("ms tail event in "),
            pl.col("category"),
            pl.lit(" (build 2026."),
            pl.col("build_num").cast(pl.String),
            pl.lit(", "),
            pl.col("region"),
            pl.lit("): "),
            pl.col("symptom"),
            pl.lit(". "),
            pl.col("action"),
            pl.lit(" [#"),
            pl.col("ticket_id").cast(pl.String),
            pl.lit("]."),
        ]
    )

    text_expr = (
        pl.when(pl.col("template_id") == 0)
        .then(t0)
        .when(pl.col("template_id") == 1)
        .then(t1)
        .when(pl.col("template_id") == 2)
        .then(t2)
        .otherwise(t3)
    )

    return df.select(
        pl.col("snapshot_id"),
        pl.col("category"),
        text_expr.alias("text"),
        pl.lit(False).alias("is_synthetic_ground_truth"),
    )


def _build_rot_frame(
    n_rows: int,
    snapshot_id: str,
    rot_rate: float,
    rng: np.random.Generator,
) -> pl.DataFrame:
    if n_rows == 0:
        return pl.DataFrame(
            schema={
                "snapshot_id": pl.String,
                "category": pl.String,
                "text": pl.String,
                "is_synthetic_ground_truth": pl.Boolean,
            }
        )

    # Tail truncation: sample only from top 5 head topics.
    head_idx = rng.integers(0, 5, size=n_rows)

    # Shrinking paraphrase pool as rot intensifies.
    pool_scale = max(1, round(len(_ROT_BODIES) * max(0.35, 1.0 - 0.55 * rot_rate)))
    filler_idx = rng.integers(0, min(len(_ROT_FILLERS), max(2, pool_scale)), size=n_rows)
    body_idx = rng.integers(0, min(len(_ROT_BODIES), max(2, pool_scale)), size=n_rows)
    swap_idx = rng.integers(0, len(_ROT_SWAPS), size=n_rows)
    closer_idx = rng.integers(0, min(len(_ROT_CLOSERS), max(2, pool_scale)), size=n_rows)

    df = pl.DataFrame(
        {
            "snapshot_id": pl.Series("snapshot_id", [snapshot_id] * n_rows, dtype=pl.String),
            "category": _sample_vocab_series(HEAD_TOPICS[:5], head_idx, "category"),
            "filler": _sample_vocab_series(_ROT_FILLERS, filler_idx, "filler"),
            "body": _sample_vocab_series(_ROT_BODIES, body_idx, "body"),
            "swap": _sample_vocab_series(_ROT_SWAPS, swap_idx, "swap"),
            "closer": _sample_vocab_series(_ROT_CLOSERS, closer_idx, "closer"),
        }
    )

    text_expr = pl.concat_str(
        [
            pl.col("filler"),
            pl.lit(" within "),
            pl.col("category"),
            pl.lit(", "),
            pl.col("body"),
            pl.lit(" and "),
            pl.col("swap"),
            pl.lit(" meets expectations. "),
            pl.col("closer"),
        ]
    )

    return df.select(
        pl.col("snapshot_id"),
        pl.col("category"),
        text_expr.alias("text"),
        pl.lit(True).alias("is_synthetic_ground_truth"),
    )


def generate_rot_dataset(
    output_dir: Path,
    rows_per_snapshot: int = 100_000,
    snapshots: int = 6,
    seed: int = 42,
    rot_schedule: Sequence[float] | None = None,
) -> DatasetManifest:
    """Generate a deterministic multi-snapshot Parquet dataset with synthetic rot."""
    if rows_per_snapshot <= 0:
        raise ValueError(f"rows_per_snapshot must be positive, got {rows_per_snapshot}")

    schedule = _resolve_rot_schedule(snapshots, rot_schedule)
    out_path = output_dir.resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(seed)
    topic_probs = _zipf_topic_probs(len(ALL_TOPICS))

    for snap_idx, rot_rate in enumerate(schedule):
        year = 2026 + (snap_idx // 12)
        month = (snap_idx % 12) + 1
        snapshot_id = f"{year:04d}-{month:02d}"

        n_rot = round(rows_per_snapshot * rot_rate)
        n_organic = rows_per_snapshot - n_rot

        organic_df = _build_organic_frame(n_organic, snapshot_id, rng, topic_probs)
        rot_df = _build_rot_frame(n_rot, snapshot_id, rot_rate, rng)

        combined = pl.concat([organic_df, rot_df], how="vertical")
        perm = rng.permutation(rows_per_snapshot)
        shuffled = combined[perm]

        final_df = shuffled.with_row_index("row_seq").select(
            pl.concat_str([pl.lit(f"{snapshot_id}-"), pl.col("row_seq").cast(pl.String)]).alias(
                "id"
            ),
            pl.col("snapshot_id"),
            pl.col("category"),
            pl.col("text"),
            pl.col("is_synthetic_ground_truth"),
        )

        target_file = out_path / f"{snapshot_id}.parquet"
        final_df.write_parquet(target_file, compression="zstd", compression_level=3)

    return discover_snapshots(out_path, text_column="text", category_column="category")
