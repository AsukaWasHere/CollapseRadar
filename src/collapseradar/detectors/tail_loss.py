"""Detector 1: Vocabulary entropy, rare-token survival, and Zipf long-tail decay."""

from __future__ import annotations

from collections import Counter
from time import perf_counter

import numpy as np
import polars as pl

from collapseradar.ingest import iter_snapshot_batches
from collapseradar.models import SnapshotSource, TailLossResult, ZipfPoint

_TOKEN_PATTERN = r"[\p{L}\p{N}]{2,}"


class TailLossAccumulator:
    """Incremental batch accumulator for vocabulary entropy and Zipf decay metrics."""

    def __init__(
        self,
        text_column: str,
        category_column: str | None = None,
        max_vocab: int = 250_000,
    ) -> None:
        self.text_column = text_column
        self.category_column = category_column
        self.max_vocab = max_vocab
        self._token_counts: Counter[str] = Counter()
        self._category_counts: Counter[str] = Counter()
        self._total_tokens = 0
        self._elapsed_ms = 0.0

    def update(self, df: pl.DataFrame) -> None:
        """Ingest one Polars DataFrame batch."""
        t0 = perf_counter()

        token_df = (
            df.select(
                pl.col(self.text_column)
                .cast(pl.String)
                .fill_null("")
                .str.to_lowercase()
                .str.extract_all(_TOKEN_PATTERN)
                .explode()
                .drop_nulls()
                .alias("tok")
            )
            .group_by("tok")
            .len()
        )

        if token_df.height > 0:
            tokens = token_df["tok"].to_list()
            counts = token_df["len"].to_list()
            for tok, cnt in zip(tokens, counts, strict=True):
                c_int = int(cnt)
                self._token_counts[tok] += c_int
                self._total_tokens += c_int

            if len(self._token_counts) > int(self.max_vocab * 1.25):
                self._token_counts = Counter(dict(self._token_counts.most_common(self.max_vocab)))

        if self.category_column is not None and self.category_column in df.columns:
            cat_df = (
                df.select(pl.col(self.category_column).cast(pl.String).drop_nulls().alias("cat"))
                .group_by("cat")
                .len()
            )
            if cat_df.height > 0:
                cats = cat_df["cat"].to_list()
                cat_lens = cat_df["len"].to_list()
                for cat, cnt in zip(cats, cat_lens, strict=True):
                    self._category_counts[cat] += int(cnt)

        self._elapsed_ms += (perf_counter() - t0) * 1000.0

    def finalize(self, baseline_rare_token_count: int | None = None) -> TailLossResult:
        """Compute final entropy, rare-token survival, Zipf slope, and curve points."""
        t0 = perf_counter()

        cat_entropy: float | None = None
        active_cats: int | None = None
        if self._category_counts:
            c_arr = np.fromiter(self._category_counts.values(), dtype=np.float64)
            c_total = float(c_arr.sum())
            if c_total > 0.0:
                c_probs = c_arr / c_total
                c_probs = c_probs[c_probs > 0.0]
                cat_entropy = float(-np.sum(c_probs * np.log2(c_probs)))
                active_cats = len(self._category_counts)

        if not self._token_counts or self._total_tokens == 0:
            elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
            return TailLossResult(
                token_entropy_bits=0.0,
                type_token_ratio=0.0,
                rare_token_share=0.0,
                rare_token_survival_ratio=1.0 if baseline_rare_token_count is None else 0.0,
                rare_token_count=0,
                category_entropy_bits=cat_entropy,
                active_category_count=active_cats,
                zipf_slope=0.0,
                vocab_size=0,
                total_tokens=0,
                zipf_curve=[],
                duration_ms=round(elapsed_ms, 2),
            )

        counts = np.sort(np.fromiter(self._token_counts.values(), dtype=np.int64))[::-1]
        vocab_size = int(counts.size)
        count_sum = int(counts.sum())
        probs = counts.astype(np.float64) / float(count_sum)

        nonzero_probs = probs[probs > 0.0]
        token_entropy_bits = float(-np.sum(nonzero_probs * np.log2(nonzero_probs)))
        type_token_ratio = min(1.0, float(vocab_size / self._total_tokens))

        rare_mask = probs <= 1e-4
        rare_token_count = int(np.sum(rare_mask))
        rare_token_share = float(rare_token_count / vocab_size) if vocab_size > 0 else 0.0

        if baseline_rare_token_count is not None and baseline_rare_token_count > 0:
            rare_survival = float(rare_token_count / baseline_rare_token_count)
        else:
            rare_survival = 1.0

        fit_k = min(500, vocab_size)
        if fit_k >= 2:
            ranks = np.arange(1, fit_k + 1, dtype=np.float64)
            log_ranks = np.log10(ranks)
            log_freqs = np.log10(counts[:fit_k].astype(np.float64))
            slope, _ = np.polyfit(log_ranks, log_freqs, 1)
            zipf_slope = float(slope)
        else:
            zipf_slope = 0.0

        curve_ranks = np.unique(
            np.geomspace(1, vocab_size, num=min(40, vocab_size)).astype(np.int64)
        )
        zipf_curve = [
            ZipfPoint(rank=int(r), probability=round(float(probs[r - 1]), 8)) for r in curve_ranks
        ]

        elapsed_ms = self._elapsed_ms + (perf_counter() - t0) * 1000.0
        return TailLossResult(
            token_entropy_bits=round(token_entropy_bits, 4),
            type_token_ratio=round(type_token_ratio, 6),
            rare_token_share=round(rare_token_share, 6),
            rare_token_survival_ratio=round(rare_survival, 4),
            rare_token_count=rare_token_count,
            category_entropy_bits=round(cat_entropy, 4) if cat_entropy is not None else None,
            active_category_count=active_cats,
            zipf_slope=round(zipf_slope, 4),
            vocab_size=vocab_size,
            total_tokens=self._total_tokens,
            zipf_curve=zipf_curve,
            duration_ms=round(elapsed_ms, 2),
        )


def detect_tail_loss(
    snapshot: SnapshotSource,
    text_column: str,
    category_column: str | None = None,
    batch_size: int = 50_000,
    baseline_rare_token_count: int | None = None,
) -> TailLossResult:
    """Run streaming TailLoss detection over a single snapshot."""
    acc = TailLossAccumulator(text_column=text_column, category_column=category_column)
    cols = [text_column]
    if category_column is not None:
        cols.append(category_column)
    for batch in iter_snapshot_batches(
        snapshot, text_column=text_column, batch_size=batch_size, columns=cols
    ):
        df = pl.from_arrow(batch)
        if isinstance(df, pl.DataFrame):
            acc.update(df)
    return acc.finalize(baseline_rare_token_count=baseline_rare_token_count)
