"""Out-of-core dataset quarantine filter removing synthetic-rot duplicate storms."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq

from collapseradar.detectors.near_dupes import _compute_simhashes_vectorized
from collapseradar.ingest import discover_snapshots, iter_snapshot_batches
from collapseradar.models import QuarantineResult

_MAX_ANCHORS_PER_BUCKET = 32


def quarantine_dataset(
    input_path: Path,
    output_dir: Path,
    dedup_hamming: int = 4,
    text_column: str | None = None,
    category_column: str | None = None,
    batch_size: int = 50_000,
) -> QuarantineResult:
    """Stream snapshots out-of-core, quarantine duplicate-storm & empty rows, and write Parquet."""
    if not 0 <= dedup_hamming <= 64:
        raise ValueError(f"dedup_hamming must be in [0, 64], got {dedup_hamming}")

    manifest = discover_snapshots(
        input_path,
        text_column=text_column,
        category_column=category_column,
    )
    resolved_out = output_dir.resolve()
    resolved_out.mkdir(parents=True, exist_ok=True)
    clean_path = resolved_out / "clean.parquet"
    quarantine_path = resolved_out / "quarantined.parquet"

    seen_exact: set[int] = set()
    band_buckets: tuple[dict[int, list[int]], ...] = ({}, {}, {}, {})

    clean_writer: pq.ParquetWriter | None = None
    quarantine_writer: pq.ParquetWriter | None = None
    schema_ref: pa.Schema | None = None

    input_rows = 0
    kept_rows = 0
    quarantined_rows = 0

    try:
        for snap in manifest.snapshots:
            cols = list(snap.column_schema.keys()) or [manifest.text_column]
            for batch in iter_snapshot_batches(
                snap,
                text_column=manifest.text_column,
                batch_size=batch_size,
                columns=cols,
            ):
                if schema_ref is None:
                    schema_ref = batch.schema
                if batch.num_rows == 0:
                    continue

                df = pl.from_arrow(batch)
                if not isinstance(df, pl.DataFrame):
                    continue

                n = df.height
                input_rows += n

                norm_series = (
                    df[manifest.text_column]
                    .cast(pl.String)
                    .fill_null("")
                    .str.to_lowercase()
                    .str.replace_all(r"[^\p{L}\p{N}\s]+", " ")
                    .str.replace_all(r"\s+", " ")
                    .str.strip_chars()
                )
                exact_hashes = norm_series.hash(seed=42).to_list()
                norm_texts = norm_series.to_list()

                # Compute SimHash only for non-empty texts not already seen by exact hash.
                unseen_indices: list[int] = []
                unseen_texts: list[str] = []
                for idx, (norm_txt, eh) in enumerate(zip(norm_texts, exact_hashes, strict=True)):
                    if norm_txt and int(eh) not in seen_exact:
                        unseen_indices.append(idx)
                        unseen_texts.append(norm_txt)

                unseen_simhashes = (
                    _compute_simhashes_vectorized(unseen_texts)
                    if unseen_texts
                    else np.empty(0, dtype=np.uint64)
                )
                simhash_by_row: dict[int, int] = {
                    row_idx: int(sh)
                    for row_idx, sh in zip(unseen_indices, unseen_simhashes, strict=True)
                }

                keep_mask = np.zeros(n, dtype=bool)
                for idx, (norm_txt, eh_raw) in enumerate(
                    zip(norm_texts, exact_hashes, strict=True)
                ):
                    if not norm_txt:
                        continue
                    eh = int(eh_raw)
                    if eh in seen_exact:
                        continue

                    sh = simhash_by_row[idx]
                    is_near_dup = False
                    if dedup_hamming > 0:
                        for band in range(4):
                            bkey = (sh >> (band * 16)) & 0xFFFF
                            anchors = band_buckets[band].get(bkey)
                            if anchors:
                                anchor_arr = np.asarray(anchors, dtype=np.uint64)
                                dists = np.bitwise_count(np.uint64(sh) ^ anchor_arr)
                                if bool(np.any(dists <= dedup_hamming)):
                                    is_near_dup = True
                                    break

                    seen_exact.add(eh)
                    if is_near_dup:
                        continue

                    keep_mask[idx] = True
                    for band in range(4):
                        bkey = (sh >> (band * 16)) & 0xFFFF
                        bucket = band_buckets[band].setdefault(bkey, [])
                        if len(bucket) < _MAX_ANCHORS_PER_BUCKET:
                            bucket.append(sh)

                mask_series = pl.Series("_keep", keep_mask.tolist(), dtype=pl.Boolean)
                clean_df = df.filter(mask_series)
                quar_df = df.filter(~mask_series)

                kept_rows += clean_df.height
                quarantined_rows += quar_df.height

                if clean_df.height > 0:
                    clean_tbl = clean_df.to_arrow()
                    if clean_writer is None:
                        clean_writer = pq.ParquetWriter(
                            clean_path, clean_tbl.schema, compression="zstd"
                        )
                    clean_writer.write_table(clean_tbl)

                if quar_df.height > 0:
                    quar_tbl = quar_df.to_arrow()
                    if quarantine_writer is None:
                        quarantine_writer = pq.ParquetWriter(
                            quarantine_path, quar_tbl.schema, compression="zstd"
                        )
                    quarantine_writer.write_table(quar_tbl)

        # Ensure both Parquet artifacts always exist even if one split had 0 rows.
        empty_schema = schema_ref or pa.schema([(manifest.text_column, pa.string())])
        empty_tbl = empty_schema.empty_table()
        if clean_writer is None:
            clean_writer = pq.ParquetWriter(clean_path, empty_schema, compression="zstd")
            clean_writer.write_table(empty_tbl)
        if quarantine_writer is None:
            quarantine_writer = pq.ParquetWriter(quarantine_path, empty_schema, compression="zstd")
            quarantine_writer.write_table(empty_tbl)
    finally:
        if clean_writer is not None:
            clean_writer.close()
        if quarantine_writer is not None:
            quarantine_writer.close()

    snap_label = manifest.snapshots[-1].snapshot_id if manifest.snapshots else "dataset"
    return QuarantineResult(
        snapshot_id=snap_label,
        input_rows=input_rows,
        kept_rows=kept_rows,
        quarantined_rows=quarantined_rows,
        output_path=str(clean_path),
        quarantine_path=str(quarantine_path),
    )
