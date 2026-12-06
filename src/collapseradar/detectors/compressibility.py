"""Detector 3: Zstd block compression ratio index measuring algorithmic repetitiveness."""

from __future__ import annotations

import heapq
from time import perf_counter

import numpy as np
import polars as pl
import zstandard as zstd

from collapseradar.ingest import iter_snapshot_batches
from collapseradar.models import CompressibilityResult, SnapshotSource


class CompressibilityAccumulator:
    """Deterministic stratified block sampler + Zstd level-3 compression ratio scorer."""

    def __init__(
        self,
        text_column: str,
        block_bytes: int = 65_536,
        max_blocks: int = 128,
        seed: int = 42,
    ) -> None:
        self.text_column = text_column
        self.block_bytes = block_bytes
        self.max_blocks = max_blocks
        self._target_bytes = int(block_bytes * max_blocks * 1.1)
        self._rng = np.random.default_rng(seed)
        # Max-heap of (-priority, utf8_bytes, char_len) capped to target byte budget.
        self._heap: list[tuple[float, int, str]] = []
        self._collected_bytes = 0
        self._elapsed_ms = 0.0

    def update(self, df: pl.DataFrame) -> None:
        """Sample non-empty text rows uniformly across batches up to target byte budget."""
        t0 = perf_counter()
        if df.height == 0:
            self._elapsed_ms += (perf_counter() - t0) * 1000.0
            return

        texts = (
            df.select(pl.col(self.text_column).cast(pl.String).fill_null("").alias("txt"))
            .filter(pl.col("txt").str.strip_chars() != "")["txt"]
            .to_list()
        )
        if not texts:
            self._elapsed_ms += (perf_counter() - t0) * 1000.0
            return

        priorities = self._rng.random(len(texts))
        # Take only smallest priorities from this batch if batch is large and heap is already full.
        if self._collected_bytes >= self._target_bytes and self._heap:
            worst_prio = -self._heap[0][0]
            keep_indices = np.flatnonzero(priorities < worst_prio)
        else:
            keep_indices = np.arange(len(texts))

        for idx in keep_indices:
            prio = float(priorities[idx])
            txt = str(texts[idx])
            byte_len = len(txt.encode("utf-8")) + 1
            if self._collected_bytes < self._target_bytes:
                heapq.heappush(self._heap, (-prio, byte_len, txt))
                self._collected_bytes += byte_len
            elif self._heap and prio < -self._heap[0][0]:
                _, removed_bytes, _ = heapq.heapreplace(self._heap, (-prio, byte_len, txt))
                self._collected_bytes += byte_len - removed_bytes
                while self._heap and self._collected_bytes - self._heap[0][1] >= self._target_bytes:
                    _, extra_bytes, _ = heapq.heappop(self._heap)
                    self._collected_bytes -= extra_bytes

        self._elapsed_ms += (perf_counter() - t0) * 1000.0

    def finalize(self) -> CompressibilityResult:
        """Slice sampled UTF-8 stream into 64 KB blocks and measure Zstd compression ratio."""
        t0 = perf_counter()

        if not self._heap:
            elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
            return CompressibilityResult(
                mean_compression_ratio=1.0,
                p90_compression_ratio=1.0,
                bytes_per_char=0.0,
                blocks_measured=0,
                duration_ms=round(elapsed_ms, 2),
            )

        # Deterministic ordering by priority preserves shuffled cross-snapshot mix.
        ordered_texts = [item[2] for item in sorted(self._heap, key=lambda x: -x[0])]
        joined = "\n".join(ordered_texts)
        raw_bytes = joined.encode("utf-8")
        total_chars = sum(len(t) for t in ordered_texts)
        bytes_per_char = float(len(raw_bytes) / total_chars) if total_chars > 0 else 0.0

        cctx = zstd.ZstdCompressor(level=3)
        blocks: list[bytes] = []
        if len(raw_bytes) <= self.block_bytes:
            blocks.append(raw_bytes)
        else:
            for offset in range(0, len(raw_bytes), self.block_bytes):
                chunk = raw_bytes[offset : offset + self.block_bytes]
                if len(chunk) < self.block_bytes // 2 and blocks:
                    break
                blocks.append(chunk)
                if len(blocks) >= self.max_blocks:
                    break

        ratios = np.array(
            [len(blk) / max(1, len(cctx.compress(blk))) for blk in blocks],
            dtype=np.float64,
        )

        elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
        return CompressibilityResult(
            mean_compression_ratio=round(float(np.mean(ratios)), 4),
            p90_compression_ratio=round(float(np.percentile(ratios, 90)), 4),
            bytes_per_char=round(bytes_per_char, 4),
            blocks_measured=len(blocks),
            duration_ms=round(elapsed_ms, 2),
        )


def detect_compressibility(
    snapshot: SnapshotSource,
    text_column: str,
    batch_size: int = 50_000,
    block_bytes: int = 65_536,
    max_blocks: int = 128,
    seed: int = 42,
) -> CompressibilityResult:
    """Run streaming Zstd compressibility measurement over a snapshot."""
    acc = CompressibilityAccumulator(
        text_column=text_column,
        block_bytes=block_bytes,
        max_blocks=max_blocks,
        seed=seed,
    )
    for batch in iter_snapshot_batches(
        snapshot, text_column=text_column, batch_size=batch_size, columns=[text_column]
    ):
        df = pl.from_arrow(batch)
        if isinstance(df, pl.DataFrame):
            acc.update(df)
    return acc.finalize()
