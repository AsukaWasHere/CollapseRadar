"""Detector 4: Stratified signed random-projection semantic spread & effective rank."""

from __future__ import annotations

import heapq
from time import perf_counter

import numpy as np
import polars as pl
from numpy.typing import NDArray

from collapseradar.ingest import iter_snapshot_batches
from collapseradar.models import SemanticSpreadResult, SnapshotSource

_TOKEN_PATTERN = r"[\p{L}\p{N}]{2,}"


def _build_hashed_embeddings(texts: list[str], dim: int, seed: int) -> NDArray[np.float64]:
    """Project texts onto L2-normalized signed random-projection vectors."""
    n_docs = len(texts)
    if n_docs == 0:
        return np.empty((0, dim), dtype=np.float64)

    docs_df = pl.DataFrame({"txt": pl.Series("txt", texts, dtype=pl.String)}).with_row_index(
        "doc_id"
    )
    tokens_df = (
        docs_df.select(
            pl.col("doc_id"),
            pl.col("txt").str.to_lowercase().str.extract_all(_TOKEN_PATTERN).alias("tok"),
        )
        .explode("tok")
        .drop_nulls()
    )

    if tokens_df.height == 0:
        return np.zeros((n_docs, dim), dtype=np.float64)

    with_next = tokens_df.with_columns(
        pl.col("doc_id").shift(-1).alias("next_doc"),
        pl.col("tok").shift(-1).alias("tok2"),
    )
    bigrams = with_next.filter(pl.col("doc_id") == pl.col("next_doc")).select(
        pl.col("doc_id"),
        pl.concat_str([pl.col("tok"), pl.lit("_"), pl.col("tok2")]).hash(seed=seed).alias("feat_h"),
    )
    unigrams = tokens_df.select(
        pl.col("doc_id"),
        pl.col("tok").hash(seed=seed + 17).alias("feat_h"),
    )

    feats = pl.concat([unigrams, bigrams], how="vertical")
    doc_ids = feats["doc_id"].to_numpy().astype(np.int64, copy=False)
    hashes = feats["feat_h"].to_numpy().astype(np.uint64, copy=False)

    bucket_idx = (hashes % np.uint64(dim)).astype(np.int64, copy=False)
    signs = np.where(((hashes >> np.uint64(7)) & np.uint64(1)) == np.uint64(0), 1.0, -1.0)

    emb = np.zeros((n_docs, dim), dtype=np.float64)
    np.add.at(emb, (doc_ids, bucket_idx), signs)

    norms = np.linalg.norm(emb, axis=1, keepdims=True)
    safe_norms = np.where(norms > 0.0, norms, 1.0)
    normalized: NDArray[np.float64] = emb / safe_norms
    return normalized


class SemanticSpreadAccumulator:
    """Reservoir-sampled random-projection semantic variance and rank estimator."""

    def __init__(
        self,
        text_column: str,
        sample_size: int = 3_000,
        embedding_dim: int = 128,
        seed: int = 42,
    ) -> None:
        self.text_column = text_column
        self.sample_size = sample_size
        self.embedding_dim = embedding_dim
        self.seed = seed
        self._rng = np.random.default_rng(seed)
        self._heap: list[tuple[float, str]] = []
        self._elapsed_ms = 0.0

    def update(self, df: pl.DataFrame) -> None:
        """Maintain deterministic uniform reservoir sample of non-empty texts."""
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
        if len(self._heap) >= self.sample_size and self._heap:
            cutoff = -self._heap[0][0]
            candidates = np.flatnonzero(priorities < cutoff)
        else:
            candidates = np.arange(len(texts))

        for idx in candidates:
            prio = float(priorities[idx])
            txt = str(texts[idx])
            if len(self._heap) < self.sample_size:
                heapq.heappush(self._heap, (-prio, txt))
            elif prio < -self._heap[0][0]:
                heapq.heapreplace(self._heap, (-prio, txt))

        self._elapsed_ms += (perf_counter() - t0) * 1000.0

    def finalize(self) -> SemanticSpreadResult:
        """Compute pairwise cosine distance, PCA variance concentration, and effective rank."""
        t0 = perf_counter()
        n = len(self._heap)
        if n < 2:
            elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
            return SemanticSpreadResult(
                sample_size=n,
                mean_pairwise_cosine_dist=0.0,
                top5_pca_variance_ratio=1.0 if n == 1 else 0.0,
                effective_rank=float(n),
                embedding_dim=self.embedding_dim,
                duration_ms=round(elapsed_ms, 2),
            )

        sampled_texts = [item[1] for item in sorted(self._heap, key=lambda x: -x[0])]
        emb = _build_hashed_embeddings(sampled_texts, dim=self.embedding_dim, seed=self.seed)

        n_pairs = min(10_000, n * (n - 1) // 2)
        idx_a = self._rng.integers(0, n, size=n_pairs)
        offset = self._rng.integers(1, n, size=n_pairs)
        idx_b = (idx_a + offset) % n
        cos_sim = np.sum(emb[idx_a] * emb[idx_b], axis=1)
        mean_cos_dist = float(np.mean(np.clip(1.0 - cos_sim, 0.0, 2.0)))

        centered = emb - np.mean(emb, axis=0, keepdims=True)
        singular_vals = np.linalg.svd(centered, full_matrices=False, compute_uv=False)
        variances = singular_vals**2
        total_var = float(np.sum(variances))

        if total_var <= 1e-12:
            top5_ratio = 1.0
            effective_rank = 1.0
        else:
            p_var = variances / total_var
            top5_ratio = float(np.sum(p_var[:5]))
            nz = p_var[p_var > 1e-12]
            spectral_entropy = float(-np.sum(nz * np.log(nz)))
            effective_rank = float(np.exp(spectral_entropy))

        elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
        return SemanticSpreadResult(
            sample_size=n,
            mean_pairwise_cosine_dist=round(mean_cos_dist, 6),
            top5_pca_variance_ratio=round(min(1.0, top5_ratio), 6),
            effective_rank=round(effective_rank, 4),
            embedding_dim=self.embedding_dim,
            duration_ms=round(elapsed_ms, 2),
        )


def detect_semantic_spread(
    snapshot: SnapshotSource,
    text_column: str,
    batch_size: int = 50_000,
    sample_size: int = 3_000,
    embedding_dim: int = 128,
    seed: int = 42,
) -> SemanticSpreadResult:
    """Run streaming semantic-spread & effective-rank estimation over a snapshot."""
    acc = SemanticSpreadAccumulator(
        text_column=text_column,
        sample_size=sample_size,
        embedding_dim=embedding_dim,
        seed=seed,
    )
    for batch in iter_snapshot_batches(
        snapshot, text_column=text_column, batch_size=batch_size, columns=[text_column]
    ):
        df = pl.from_arrow(batch)
        if isinstance(df, pl.DataFrame):
            acc.update(df)
    return acc.finalize()
