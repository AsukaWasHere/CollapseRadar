"""Out-of-core multi-snapshot dataset discovery and streaming batch reader."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Literal, cast

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from collapseradar.models import DatasetManifest, SnapshotSource

FileFormat = Literal["parquet", "jsonl", "csv"]

_EXTENSION_TO_FORMAT: dict[str, FileFormat] = {
    ".parquet": "parquet",
    ".jsonl": "jsonl",
    ".csv": "csv",
}
_FORMAT_PRIORITY: tuple[FileFormat, ...] = ("parquet", "jsonl", "csv")
_TEXT_CANDIDATES: tuple[str, ...] = ("text", "content", "body", "review", "message")
_CATEGORY_CANDIDATES: tuple[str, ...] = ("category", "topic", "label", "domain")
_PARTITION_CANDIDATES: tuple[str, ...] = ("snapshot_id", "snapshot", "month", "date")
_GROUND_TRUTH_COL = "is_synthetic_ground_truth"


def _quote_ident(name: str) -> str:
    escaped = name.replace('"', '""')
    return f'"{escaped}"'


def _quote_lit(value: str) -> str:
    escaped = value.replace("'", "''")
    return f"'{escaped}'"


def _is_string_type(type_name: str) -> bool:
    upper = type_name.upper()
    return any(tok in upper for tok in ("VARCHAR", "STRING", "TEXT", "CHAR", "UTF8"))


def _read_relation_expr(files: Sequence[Path], file_format: FileFormat) -> str:
    file_list = ", ".join(_quote_lit(p.resolve().as_posix()) for p in files)
    if file_format == "parquet":
        return f"read_parquet([{file_list}])"
    if file_format == "jsonl":
        return f"read_json_auto([{file_list}], format='newline_delimited')"
    return f"read_csv_auto([{file_list}], header=true)"


def _infer_format(files: Sequence[Path]) -> FileFormat:
    counts: dict[FileFormat, int] = {"parquet": 0, "jsonl": 0, "csv": 0}
    for path in files:
        fmt = _EXTENSION_TO_FORMAT.get(path.suffix.lower())
        if fmt is not None:
            counts[fmt] += 1
    for fmt in _FORMAT_PRIORITY:
        if counts[fmt] > 0:
            return fmt
    raise ValueError("No supported files (.parquet, .jsonl, .csv) found.")


def _extract_hive_snapshot_id(base_dir: Path, leaf_dir: Path) -> str:
    rel_parts = leaf_dir.relative_to(base_dir).parts
    cleaned: list[str] = []
    for part in rel_parts:
        if "=" in part:
            cleaned.append(part.split("=", 1)[1])
        else:
            cleaned.append(part)
    return "-".join(cleaned) if cleaned else leaf_dir.name


def _collect_snapshot_groups(
    input_path: Path,
) -> list[tuple[str, Path, list[Path], FileFormat]]:
    """Return sorted (snapshot_id, source_path, files, file_format) groups."""
    resolved = input_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Input path does not exist: {resolved}")

    if resolved.is_file():
        fmt = _EXTENSION_TO_FORMAT.get(resolved.suffix.lower())
        if fmt is None:
            raise ValueError(
                f"Unsupported file format '{resolved.suffix}'. Expected .parquet, .jsonl, or .csv."
            )
        return [(resolved.stem, resolved, [resolved], fmt)]

    direct_files = sorted(
        p
        for p in resolved.iterdir()
        if p.is_file() and p.suffix.lower() in _EXTENSION_TO_FORMAT and not p.name.startswith(".")
    )
    if direct_files:
        fmt = _infer_format(direct_files)
        matching = [p for p in direct_files if _EXTENSION_TO_FORMAT.get(p.suffix.lower()) == fmt]
        return [(p.stem, p, [p], fmt) for p in matching]

    dir_files: dict[Path, list[Path]] = {}
    for candidate in sorted(resolved.rglob("*")):
        if (
            candidate.is_file()
            and candidate.suffix.lower() in _EXTENSION_TO_FORMAT
            and not candidate.name.startswith(".")
        ):
            dir_files.setdefault(candidate.parent, []).append(candidate)

    if not dir_files:
        raise ValueError(f"No supported snapshot files (.parquet, .jsonl, .csv) in {resolved}")

    groups: list[tuple[str, Path, list[Path], FileFormat]] = []
    for leaf_dir, paths in dir_files.items():
        fmt = _infer_format(paths)
        matching = sorted(p for p in paths if _EXTENSION_TO_FORMAT.get(p.suffix.lower()) == fmt)
        snapshot_id = _extract_hive_snapshot_id(resolved, leaf_dir)
        groups.append((snapshot_id, leaf_dir, matching, fmt))

    groups.sort(key=lambda item: (item[0], item[1].as_posix()))
    return groups


def _read_schema_map(
    con: duckdb.DuckDBPyConnection,
    files: Sequence[Path],
    file_format: FileFormat,
) -> dict[str, str]:
    if file_format == "parquet" and len(files) == 1:
        arrow_schema = pq.read_schema(files[0])
        return {field.name: str(field.type) for field in arrow_schema}

    rel_expr = _read_relation_expr(files, file_format)
    rows = con.execute(f"DESCRIBE SELECT * FROM {rel_expr}").fetchall()
    return {str(row[0]): str(row[1]) for row in rows}


def _find_case_insensitive(schema_map: dict[str, str], name: str) -> str | None:
    lower_lookup = {col.lower(): col for col in schema_map}
    return lower_lookup.get(name.lower())


def _detect_text_column(
    con: duckdb.DuckDBPyConnection,
    files: Sequence[Path],
    file_format: FileFormat,
    schema_map: dict[str, str],
    explicit_text_column: str | None,
) -> str:
    if explicit_text_column is not None:
        matched = _find_case_insensitive(schema_map, explicit_text_column)
        if matched is None:
            raise ValueError(
                f"Text column '{explicit_text_column}' not found in schema: "
                f"{list(schema_map.keys())}"
            )
        return matched

    for candidate in _TEXT_CANDIDATES:
        matched = _find_case_insensitive(schema_map, candidate)
        if matched is not None and _is_string_type(schema_map[matched]):
            return matched

    string_cols = [col for col, dtype in schema_map.items() if _is_string_type(dtype)]
    if not string_cols:
        raise ValueError(
            f"Could not auto-detect a string text column from schema: {list(schema_map.keys())}"
        )
    if len(string_cols) == 1:
        return string_cols[0]

    rel_expr = _read_relation_expr(files, file_format)
    avg_exprs = ", ".join(
        f"COALESCE(AVG(CAST(LENGTH({_quote_ident(col)}) AS DOUBLE)), 0.0)" for col in string_cols
    )
    sample_query = f"SELECT {avg_exprs} FROM (SELECT * FROM {rel_expr} LIMIT 10000)"
    row = con.execute(sample_query).fetchone()
    if row is None:
        return string_cols[0]

    best_idx = max(range(len(string_cols)), key=lambda idx: float(row[idx] or 0.0))
    return string_cols[best_idx]


def _detect_category_column(
    schema_map: dict[str, str],
    explicit_category_column: str | None,
) -> str | None:
    if explicit_category_column is not None:
        matched = _find_case_insensitive(schema_map, explicit_category_column)
        if matched is None:
            raise ValueError(
                f"Category column '{explicit_category_column}' not found in schema: "
                f"{list(schema_map.keys())}"
            )
        return matched

    for candidate in _CATEGORY_CANDIDATES:
        matched = _find_case_insensitive(schema_map, candidate)
        if matched is not None:
            return matched
    return None


def _detect_partition_column(schema_map: dict[str, str], text_column: str) -> str | None:
    for candidate in _PARTITION_CANDIDATES:
        matched = _find_case_insensitive(schema_map, candidate)
        if matched is not None and matched != text_column:
            return matched
    return None


def _inspect_group_stats(
    con: duckdb.DuckDBPyConnection,
    files: Sequence[Path],
    file_format: FileFormat,
    text_column: str,
    schema_map: dict[str, str],
    partition_column: str | None = None,
    partition_value: str | None = None,
) -> tuple[int, int, float, float | None]:
    """Compute exact row_count, null_text_count, avg_char_len, and optional rot rate."""
    rel_expr = _read_relation_expr(files, file_format)
    text_ident = _quote_ident(text_column)

    gt_col = _find_case_insensitive(schema_map, _GROUND_TRUTH_COL)
    if gt_col is not None:
        gt_ident = _quote_ident(gt_col)
        gt_expr = (
            f", AVG(CASE WHEN LOWER(CAST({gt_ident} AS VARCHAR)) IN ('true', '1') THEN 1.0 "
            f"WHEN LOWER(CAST({gt_ident} AS VARCHAR)) IN ('false', '0') THEN 0.0 "
            f"ELSE TRY_CAST({gt_ident} AS DOUBLE) END)"
        )
    else:
        gt_expr = ", CAST(NULL AS DOUBLE)"

    where_clause = ""
    if partition_column is not None and partition_value is not None:
        part_ident = _quote_ident(partition_column)
        where_clause = f" WHERE CAST({part_ident} AS VARCHAR) = {_quote_lit(partition_value)}"

    query = (
        "SELECT "
        "COUNT(*), "
        f"COALESCE(SUM(CASE WHEN {text_ident} IS NULL THEN 1 ELSE 0 END), 0), "
        f"COALESCE(AVG(CAST(LENGTH(CAST({text_ident} AS VARCHAR)) AS DOUBLE)), 0.0)"
        f"{gt_expr} "
        f"FROM {rel_expr}{where_clause}"
    )
    row = con.execute(query).fetchone()
    if row is None:
        return 0, 0, 0.0, None

    row_count = int(row[0] or 0)
    null_count = int(row[1] or 0)
    avg_len = float(row[2] or 0.0)
    gt_rate = float(row[3]) if row[3] is not None else None
    return row_count, null_count, avg_len, gt_rate


def discover_snapshots(
    input_path: Path,
    text_column: str | None = None,
    category_column: str | None = None,
) -> DatasetManifest:
    """Discover and inspect multi-snapshot datasets strictly out-of-core."""
    resolved_input = input_path.resolve()
    groups = _collect_snapshot_groups(resolved_input)

    snapshots: list[SnapshotSource] = []
    with duckdb.connect(database=":memory:") as con:
        first_schema = _read_schema_map(con, groups[0][2], groups[0][3])
        resolved_text_col = _detect_text_column(
            con, groups[0][2], groups[0][3], first_schema, text_column
        )
        resolved_cat_col = _detect_category_column(first_schema, category_column)

        if resolved_input.is_file() and len(groups) == 1:
            _, file_path, files, fmt = groups[0]
            file_bytes = file_path.stat().st_size
            part_col = _detect_partition_column(first_schema, resolved_text_col)
            if part_col is not None:
                part_ident = _quote_ident(part_col)
                rel_expr = _read_relation_expr(files, fmt)
                part_rows = con.execute(
                    f"SELECT DISTINCT CAST({part_ident} AS VARCHAR) AS sid "
                    f"FROM {rel_expr} WHERE {part_ident} IS NOT NULL ORDER BY sid"
                ).fetchall()
                part_values = [str(r[0]) for r in part_rows]
                if part_values:
                    raw_stats: list[tuple[str, int, int, float, float | None]] = []
                    total_part_rows = 0
                    for pval in part_values:
                        rc, nc, avg_len, gt = _inspect_group_stats(
                            con,
                            files,
                            fmt,
                            resolved_text_col,
                            first_schema,
                            partition_column=part_col,
                            partition_value=pval,
                        )
                        raw_stats.append((pval, rc, nc, avg_len, gt))
                        total_part_rows += rc

                    allocated = 0
                    for idx, (pval, rc, nc, avg_len, gt) in enumerate(raw_stats):
                        if idx == len(raw_stats) - 1:
                            share_bytes = max(0, file_bytes - allocated)
                        elif total_part_rows > 0:
                            share_bytes = round(file_bytes * (rc / total_part_rows))
                            allocated += share_bytes
                        else:
                            share_bytes = 0
                        snapshots.append(
                            SnapshotSource(
                                snapshot_id=pval,
                                source_path=str(file_path),
                                file_format=fmt,
                                partition_column=part_col,
                                partition_value=pval,
                                row_count=rc,
                                file_size_bytes=share_bytes,
                                null_text_count=nc,
                                avg_char_len=round(avg_len, 2),
                                column_schema=first_schema,
                                ground_truth_rot_rate=gt,
                            )
                        )
                    return DatasetManifest(
                        input_path=str(resolved_input),
                        text_column=resolved_text_col,
                        category_column=resolved_cat_col,
                        snapshots=snapshots,
                        total_rows=sum(s.row_count for s in snapshots),
                        total_size_bytes=file_bytes,
                    )

        for snapshot_id, source_path, files, fmt in groups:
            schema_map = _read_schema_map(con, files, fmt)
            if _find_case_insensitive(schema_map, resolved_text_col) is None:
                raise ValueError(
                    f"Snapshot '{snapshot_id}' is missing required text column "
                    f"'{resolved_text_col}'."
                )
            file_bytes = sum(f.stat().st_size for f in files)
            rc, nc, avg_len, gt = _inspect_group_stats(
                con,
                files,
                fmt,
                resolved_text_col,
                schema_map,
            )
            snapshots.append(
                SnapshotSource(
                    snapshot_id=snapshot_id,
                    source_path=str(source_path),
                    file_format=fmt,
                    row_count=rc,
                    file_size_bytes=file_bytes,
                    null_text_count=nc,
                    avg_char_len=round(avg_len, 2),
                    column_schema=schema_map,
                    ground_truth_rot_rate=gt,
                )
            )

    return DatasetManifest(
        input_path=str(resolved_input),
        text_column=resolved_text_col,
        category_column=resolved_cat_col,
        snapshots=snapshots,
        total_rows=sum(s.row_count for s in snapshots),
        total_size_bytes=sum(s.file_size_bytes for s in snapshots),
    )


def _resolve_snapshot_files(snapshot: SnapshotSource) -> list[Path]:
    source = Path(snapshot.source_path)
    if source.is_file():
        return [source]
    if source.is_dir():
        ext = f".{snapshot.file_format}"
        files = sorted(p for p in source.iterdir() if p.is_file() and p.suffix.lower() == ext)
        if files:
            return files
    raise FileNotFoundError(f"Snapshot source path has no readable files: {snapshot.source_path}")


def iter_snapshot_batches(
    snapshot: SnapshotSource,
    text_column: str,
    batch_size: int = 50_000,
    columns: Sequence[str] | None = None,
) -> Iterator[pa.RecordBatch]:
    """Stream PyArrow RecordBatches from a snapshot without loading the full dataset."""
    if batch_size <= 0:
        raise ValueError(f"batch_size must be positive, got {batch_size}")

    files = _resolve_snapshot_files(snapshot)
    selected = list(columns) if columns is not None else [text_column]
    if text_column not in selected:
        selected.insert(0, text_column)

    select_clause = ", ".join(_quote_ident(col) for col in selected)
    rel_expr = _read_relation_expr(files, snapshot.file_format)

    where_clause = ""
    if snapshot.partition_column is not None and snapshot.partition_value is not None:
        part_ident = _quote_ident(snapshot.partition_column)
        where_clause = (
            f" WHERE CAST({part_ident} AS VARCHAR) = {_quote_lit(snapshot.partition_value)}"
        )

    query = f"SELECT {select_clause} FROM {rel_expr}{where_clause}"
    with duckdb.connect(database=":memory:") as con:
        reader = con.sql(query).to_arrow_reader(batch_size=batch_size)
        for batch in reader:
            yield cast(pa.RecordBatch, batch)
