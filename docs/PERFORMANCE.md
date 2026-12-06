# CollapseRadar Performance Benchmark (1,000,000 Rows)

Measured directly on local hardware via [`scripts/benchmark_1m.py`](../scripts/benchmark_1m.py) without mocks or synthetic shortcuts.

## Test Environment

- **OS:** Windows 11 (`x86_64`)
- **Python:** 3.11.9 (`.venv`)
- **Storage & Compute Engines:** DuckDB `2.0.1`, Polars `2.2.0`, PyArrow `26.0.1`, Zstandard `0.26.0`, NumPy `2.4.6`
- **Dataset:** 1,000,000 rows across 5 monthly Zstd-compressed Parquet snapshots (`5 × 200,000` rows)
- **Injected Rot Schedule:** `0% → 8% → 22% → 42% → 62%` (detectors run 100% blind on `text` and `category` only)

## End-to-End Throughput & Footprint

| Stage | Wall-Clock Time | Throughput | Disk / Memory |
| --- | ---: | ---: | --- |
| Vectorized Demo Generation (`NumPy + Polars`) | `0.91 s` | `1,103,049 rows/sec` | `19.08 MB` Zstd Parquet input |
| Out-of-Core Discovery (`DuckDB + PyArrow`) | `0.156 s` | — | Columnar metadata + projection pushdown |
| Blind 4-Signal Scan (all 5 snapshots) | `34.55 s` | `28,945 rows/sec` | `1,984.1 MB` Peak Working Set (OS RSS) |
| Timeline Forecaster (`evaluate_timeline`) | `0.18 ms` | — | `8` early-warning alerts emitted |
| Streaming Quarantine (`dedup_hamming=4`) | `39.49 s` | `25,324 rows/sec` | `18.82 MB` `clean.parquet` (`697,789` kept, `302,211` quarantined) |

## Per-Detector Breakdown (Across 1,000,000 Rows)

| Detector | Cumulative Time (ms) | Share of Scan | Method |
| --- | ---: | ---: | --- |
| Tail-Loss & Zipf (`tail_loss.py`) | `1,980.5 ms` | `5.7%` | Polars streaming regex tokenization + bounded vocab entropy & rank-500 Zipf fit |
| Near-Dupes LSH (`near_dupes.py`) | `30,859.3 ms` | `89.3%` | Exact 64-bit hash + vectorized 64-bit shingle SimHash + 4 × 16-bit LSH banding |
| Zstd Compressibility (`compressibility.py`) | `704.1 ms` | `2.0%` | Stratified `64 KB` UTF-8 blocks compressed with `zstandard` level 3 |
| Semantic Spread (`semantic_spread.py`) | `528.0 ms` | `1.5%` | Stratified reservoir (`N=3,000`) 128-dim signed random projection + SVD effective rank |

## Per-Snapshot Blind Signal Progression

| Snapshot | Ground-Truth Rot | Health Score | Status | Token Entropy | Near-Dup Rate | Zstd Ratio | Effective Rank | Scan Time |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `2026-01` | `0%` | `98.4 / 100` | `healthy` | `8.819 bits` | `2.3%` | `7.29x` | `65.9` | `9,247 ms` |
| `2026-02` | `8%` | `91.8 / 100` | `healthy` | `8.976 bits` | `9.6%` | `7.17x` | `67.2` | `8,517 ms` |
| `2026-03` | `22%` | `72.9 / 100` | `healthy` | `8.930 bits` | `23.3%` | `7.75x` | `61.2` | `7,156 ms` |
| `2026-04` | `42%` | `38.8 / 100` | `critical` | `8.616 bits` | `42.6%` | `8.79x` | `49.1` | `5,519 ms` |
| `2026-05` | `62%` | `8.5 / 100` | `critical` | `8.042 bits` | `62.2%` | `10.28x` | `38.1` | `4,020 ms` |

## Quarantine Recovery Verification

Scanning the emitted `clean.parquet` (`697,789` kept rows, `302,211` quarantined rows) with the same blind pipeline:

- **Health Score:** `8.5 / 100 (critical)` &rarr; **`99.6 / 100 (healthy)`**
- **Near-Duplicate Rate:** `62.2%` &rarr; **`0.00%`**

Reproduce anytime with:

```powershell
.\.venv\Scripts\python.exe .\scripts\benchmark_1m.py
```
