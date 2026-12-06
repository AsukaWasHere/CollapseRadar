"""Detector 2: Vectorized 64-bit SimHash + 4-band LSH near-duplicate storm detector."""

from __future__ import annotations

from time import perf_counter

import numpy as np
import polars as pl
from numpy.typing import NDArray

from collapseradar.ingest import iter_snapshot_batches
from collapseradar.models import DuplicateClusterSample, NearDupesResult, SnapshotSource

_BIT_POSITIONS: NDArray[np.uint64] = np.arange(64, dtype=np.uint64)
_MAX_BUCKET_SCAN = 32


class _DisjointSet:
    """Path-compressed Union-Find over integer node indices."""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            nxt = self.parent[x]
            self.parent[x] = root
            x = nxt
        return root

    def union(self, a: int, b: int) -> None:
        ra = self.find(a)
        rb = self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def _compute_simhashes_vectorized(norm_texts: list[str]) -> NDArray[np.uint64]:
    """Compute 64-bit word-shingle SimHash values in vectorized Polars + NumPy."""
    n_docs = len(norm_texts)
    if n_docs == 0:
        return np.empty(0, dtype=np.uint64)

    docs_df = pl.DataFrame({"norm": pl.Series("norm", norm_texts, dtype=pl.String)}).with_row_index(
        "doc_id"
    )

    tokens_df = (
        docs_df.select(
            pl.col("doc_id"),
            pl.col("norm").str.split(" ").alias("w"),
        )
        .explode("w")
        .filter(pl.col("w") != "")
    )

    if tokens_df.height == 0:
        return np.zeros(n_docs, dtype=np.uint64)

    with_next = tokens_df.with_columns(
        pl.col("doc_id").shift(-1).alias("next_doc"),
        pl.col("w").shift(-1).alias("w2"),
    )

    bigrams = with_next.filter(pl.col("doc_id") == pl.col("next_doc")).select(
        pl.col("doc_id"),
        pl.concat_str([pl.col("w"), pl.lit(" "), pl.col("w2")]).hash(seed=1337).alias("shingle_h"),
    )

    # Include unigrams so single-word or 2-word texts still produce stable SimHash bits.
    unigrams = tokens_df.select(
        pl.col("doc_id"),
        pl.col("w").hash(seed=7919).alias("shingle_h"),
    )

    shingles_df = pl.concat([bigrams, unigrams], how="vertical")
    doc_ids = shingles_df["doc_id"].to_numpy().astype(np.int64, copy=False)
    hashes = shingles_df["shingle_h"].to_numpy().astype(np.uint64, copy=False)

    if hashes.size == 0:
        return np.zeros(n_docs, dtype=np.uint64)

    simhash = np.zeros(n_docs, dtype=np.uint64)
    for bit in range(64):
        bit_set = ((hashes >> np.uint64(bit)) & np.uint64(1)) == np.uint64(1)
        weights = np.where(bit_set, 1.0, -1.0)
        votes = np.bincount(doc_ids, weights=weights, minlength=n_docs)
        positive = votes > 0.0
        simhash |= positive.astype(np.uint64) << np.uint64(bit)

    return simhash


def _truncate_preview(text: str, max_len: int = 220) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


class NearDupesAccumulator:
    """Streaming exact-duplicate + SimHash LSH near-duplicate detector."""

    def __init__(
        self,
        text_column: str,
        max_analyzed_rows: int = 250_000,
        hamming_threshold: int = 4,
        expected_total_rows: int | None = None,
    ) -> None:
        self.text_column = text_column
        self.max_analyzed_rows = max_analyzed_rows
        self.hamming_threshold = hamming_threshold
        self._stride = (
            max(1, expected_total_rows // max_analyzed_rows)
            if expected_total_rows and expected_total_rows > max_analyzed_rows
            else 1
        )
        self._total_rows = 0
        self._non_empty_rows = 0
        self._analyzed_rows = 0
        self._exact_hash_chunks: list[NDArray[np.uint64]] = []
        self._sampled_exact_counts: dict[int, int] = {}
        self._sampled_norm_texts: dict[int, str] = {}
        self._sampled_raw_texts: dict[int, str] = {}
        self._elapsed_ms = 0.0

    def update(self, df: pl.DataFrame) -> None:
        """Ingest one Polars DataFrame batch."""
        t0 = perf_counter()
        batch_len = df.height
        if batch_len == 0:
            self._elapsed_ms += (perf_counter() - t0) * 1000.0
            return

        self._total_rows += batch_len

        norm_df = df.select(
            pl.col(self.text_column).cast(pl.String).fill_null("").alias("raw"),
            pl.col(self.text_column)
            .cast(pl.String)
            .fill_null("")
            .str.to_lowercase()
            .str.replace_all(r"[^\p{L}\p{N}\s]+", " ")
            .str.replace_all(r"\s+", " ")
            .str.strip_chars()
            .alias("norm"),
        ).filter(pl.col("norm") != "")

        if norm_df.height == 0:
            self._elapsed_ms += (perf_counter() - t0) * 1000.0
            return

        hashed_df = norm_df.with_columns(pl.col("norm").hash(seed=42).alias("exact_h"))
        exact_arr = hashed_df["exact_h"].to_numpy().astype(np.uint64, copy=False)
        self._non_empty_rows += int(exact_arr.size)
        self._exact_hash_chunks.append(exact_arr)

        if self._analyzed_rows < self.max_analyzed_rows:
            sampled_df = hashed_df.gather_every(self._stride) if self._stride > 1 else hashed_df

            remaining = self.max_analyzed_rows - self._analyzed_rows
            if sampled_df.height > remaining:
                sampled_df = sampled_df.head(remaining)

            self._analyzed_rows += sampled_df.height

            # Aggregate duplicates within this batch first to minimize Python dict work.
            grouped = sampled_df.group_by("exact_h").agg(
                pl.len().alias("cnt"),
                pl.col("norm").first().alias("norm"),
                pl.col("raw").first().alias("raw"),
            )
            h_list = grouped["exact_h"].to_list()
            cnt_list = grouped["cnt"].to_list()
            norm_list = grouped["norm"].to_list()
            raw_list = grouped["raw"].to_list()
            for h_val, cnt, norm_txt, raw_txt in zip(
                h_list, cnt_list, norm_list, raw_list, strict=True
            ):
                h_int = int(h_val)
                self._sampled_exact_counts[h_int] = self._sampled_exact_counts.get(h_int, 0) + int(
                    cnt
                )
                if h_int not in self._sampled_norm_texts:
                    self._sampled_norm_texts[h_int] = str(norm_txt)
                    self._sampled_raw_texts[h_int] = str(raw_txt)

        self._elapsed_ms += (perf_counter() - t0) * 1000.0

    def finalize(self) -> NearDupesResult:
        """Compute exact dup rate, SimHash LSH near-dup clusters, and UI samples."""
        t0 = perf_counter()

        if self._non_empty_rows == 0 or not self._sampled_exact_counts:
            elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
            return NearDupesResult(
                total_rows=self._total_rows,
                analyzed_rows=0,
                sampled=False,
                exact_dup_rate=0.0,
                near_dup_rate=0.0,
                cluster_count=0,
                largest_cluster_size=0,
                top_clusters=[],
                duration_ms=round(elapsed_ms, 2),
            )

        all_exact = (
            self._exact_hash_chunks[0]
            if len(self._exact_hash_chunks) == 1
            else np.concatenate(self._exact_hash_chunks)
        )
        unique_exact = int(np.unique(all_exact).size)
        exact_dup_rate = max(0.0, 1.0 - (unique_exact / self._non_empty_rows))

        exact_keys = list(self._sampled_exact_counts.keys())
        mults = [self._sampled_exact_counts[k] for k in exact_keys]
        norm_texts = [self._sampled_norm_texts[k] for k in exact_keys]
        raw_texts = [self._sampled_raw_texts[k] for k in exact_keys]
        n_unique = len(exact_keys)

        simhashes = _compute_simhashes_vectorized(norm_texts)
        dsu = _DisjointSet(n_unique)

        # 4 x 16-bit LSH banding for O(n) candidate lookup + exact Hamming verification.
        for band in range(4):
            band_keys = ((simhashes >> np.uint64(band * 16)) & np.uint64(0xFFFF)).astype(np.uint16)
            order = np.argsort(band_keys, kind="mergesort")
            sorted_keys = band_keys[order]
            split_idx = np.flatnonzero(np.diff(sorted_keys)) + 1
            starts = np.concatenate(([0], split_idx))
            ends = np.concatenate((split_idx, [n_unique]))

            for start, end in zip(starts, ends, strict=True):
                bucket_len = int(end - start)
                if bucket_len < 2:
                    continue
                bucket = order[start:end]
                if bucket_len > _MAX_BUCKET_SCAN:
                    bucket = bucket[:_MAX_BUCKET_SCAN]
                b_hashes = simhashes[bucket]
                for i in range(len(bucket) - 1):
                    anchor = int(bucket[i])
                    rest = bucket[i + 1 :]
                    dists = np.bitwise_count(b_hashes[i] ^ b_hashes[i + 1 :])
                    matches = rest[dists <= self.hamming_threshold]
                    for m_idx in matches:
                        dsu.union(anchor, int(m_idx))

        clusters: dict[int, list[int]] = {}
        for idx in range(n_unique):
            root = dsu.find(idx)
            clusters.setdefault(root, []).append(idx)

        cluster_totals: list[tuple[int, list[int]]] = []
        near_dup_excess = 0
        largest_cluster = 0

        for members in clusters.values():
            c_size = sum(mults[m] for m in members)
            if c_size >= 2:
                cluster_totals.append((c_size, members))
                near_dup_excess += c_size - 1
                if c_size > largest_cluster:
                    largest_cluster = c_size

        cluster_totals.sort(key=lambda item: item[0], reverse=True)
        near_dup_rate = (
            min(1.0, float(near_dup_excess / self._analyzed_rows))
            if self._analyzed_rows > 0
            else 0.0
        )
        # If all rows were analyzed, near_dup_rate must never be lower than exact_dup_rate.
        sampled = self._analyzed_rows < self._non_empty_rows
        if not sampled:
            near_dup_rate = max(near_dup_rate, exact_dup_rate)

        top_samples: list[DuplicateClusterSample] = []
        for cid, (c_size, members) in enumerate(cluster_totals[:8]):
            members_sorted = sorted(members, key=lambda m: mults[m], reverse=True)
            rep_idx = members_sorted[0]
            rep_text = _truncate_preview(raw_texts[rep_idx])
            if len(members_sorted) > 1:
                pair_idx = members_sorted[1]
                pair_text = _truncate_preview(raw_texts[pair_idx])
                est_hamming = int(np.bitwise_count(simhashes[rep_idx] ^ simhashes[pair_idx]))
            else:
                pair_text = rep_text
                est_hamming = 0

            top_samples.append(
                DuplicateClusterSample(
                    cluster_id=cid,
                    cluster_size=c_size,
                    estimated_hamming=min(64, est_hamming),
                    representative_text=rep_text,
                    near_duplicate_text=pair_text,
                )
            )

        elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
        return NearDupesResult(
            total_rows=self._total_rows,
            analyzed_rows=self._analyzed_rows,
            sampled=sampled,
            exact_dup_rate=round(exact_dup_rate, 6),
            near_dup_rate=round(near_dup_rate, 6),
            cluster_count=len(cluster_totals),
            largest_cluster_size=largest_cluster,
            top_clusters=top_samples,
            duration_ms=round(elapsed_ms, 2),
        )


def detect_near_dupes(
    snapshot: SnapshotSource,
    text_column: str,
    batch_size: int = 50_000,
    max_analyzed_rows: int = 250_000,
    hamming_threshold: int = 4,
) -> NearDupesResult:
    """Run streaming exact + SimHash LSH near-duplicate detection over a snapshot."""
    acc = NearDupesAccumulator(
        text_column=text_column,
        max_analyzed_rows=max_analyzed_rows,
        hamming_threshold=hamming_threshold,
        expected_total_rows=snapshot.row_count,
    )
    for batch in iter_snapshot_batches(
        snapshot, text_column=text_column, batch_size=batch_size, columns=[text_column]
    ):
        df = pl.from_arrow(batch)
        if isinstance(df, pl.DataFrame):
            acc.update(df)
    return acc.finalize()
