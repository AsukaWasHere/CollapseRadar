# CollapseRadar

**Scan. Detect. Quarantine.** — An offline Big Data synthetic-rot and model-collapse early-warning engine.

When generative models train iteratively on datasets contaminated by synthetic outputs, rare long-tail knowledge erodes, near-duplicate clichés flood the corpus, and semantic variance collapses (*Model Collapse*). **CollapseRadar** scans multi-snapshot `.parquet`, `.jsonl`, and `.csv` datasets out-of-core using **DuckDB**, **Polars**, **PyArrow**, **Zstandard**, and **NumPy**—operating 100% blind on raw text without paid cloud APIs or ground-truth labels—and quarantines duplicate storms into a clean Parquet dataset.

---

## Architecture

```text
  Parquet / JSONL / CSV (Multi-Snapshot or Hive Partitions)
                         │
                         ▼
        [1] Out-of-Core Ingestor (DuckDB + PyArrow)
            Auto-detects text/category columns & streams batches
                         │
                         ▼
        [2] Blind 4-Signal Detection Pipeline (Single-Pass)
            ├── Tail-Loss & Zipf     (Polars vocab entropy + Zipf curve)
            ├── Near-Dupes Storm     (64-bit shingle SimHash + 4×16-bit LSH)
            ├── Zstd Compressibility (64 KB stratified blocks @ level 3)
            └── Semantic Spread      (128-dim random projection + SVD rank)
                         │
                         ▼
        [3] Timeline Forecaster  ──► RadarReport + CollapseAlerts
        [4] Quarantine Engine    ──► clean.parquet + quarantined.parquet
                         │
                         ▼
        FastAPI Backend (`collapseradar serve`)  ◄──►  Next.js Liquid Glass UI (`web/`)
```

## 4 Blind Collapse Signals

1. **Tail-Loss & Zipf Decay (`tail_loss.py`):** Tokenizes text out-of-core in Polars, measures Shannon token/category entropy, tracks rare-token survival ratio relative to the earliest baseline snapshot, and fits the log-log Zipf power-law curve.
2. **Near-Duplicate Storm (`near_dupes.py`):** Combines exact 64-bit hashing with vectorized 64-bit word-shingle SimHash and 4-band (16-bit) LSH candidate verification (Hamming distance &le; 4 bits) to catch paraphrased synthetic clones and surface representative cluster samples.
3. **Zstd Compressibility (`compressibility.py`):** Compresses stratified `64 KB` UTF-8 text blocks using `zstandard` (level 3); rising `raw_bytes / compressed_bytes` flags repetitive synthetic boilerplate.
4. **Semantic Spread & Effective Rank (`semantic_spread.py`):** Builds L2-normalized 128-dim signed random-projection sketches over a uniform reservoir sample (`N=3,000`) and computes pairwise cosine distance plus SVD spectral effective rank.

---

## 1,000,000-Row Benchmark (Windows 11)

Measured directly on local hardware via `scripts/benchmark_1m.py` (`5 × 200,000` rows, `0% → 62%` injected rot, blind detection):

| Metric | Measured Result |
| --- | --- |
| **Dataset Footprint** | `1,000,000` rows (`19.08 MB` Zstd Parquet) |
| **Vectorized Demo Generation** | `0.91 s` (`1,103,049 rows/sec`) |
| **Out-of-Core Discovery** | `0.156 s` |
| **Blind 4-Signal Scan** | `34.55 s` (`28,945 rows/sec`) |
| **Timeline Forecaster** | `0.18 ms` (`8` alerts) |
| **Streaming Quarantine** | `39.49 s` (`25,324 rows/sec`, `697,789` kept / `302,211` quarantined) |
| **Peak Working Set RAM** | `1,984.1 MB` |
| **Health Score Recovery** | `8.5 / 100 (critical)` &rarr; `99.6 / 100 (healthy)` |
| **Near-Duplicate Recovery** | `62.2%` &rarr; `0.00%` |

See [`docs/PERFORMANCE.md`](docs/PERFORMANCE.md) for the full per-detector and per-snapshot breakdown.

---

## Quickstart (Windows PowerShell)

### 1. Python Backend Setup
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
.\.venv\Scripts\collapseradar.exe --help
```

### 2. Frontend Setup (`web/`)
```powershell
Push-Location .\web
npm install
Pop-Location
```

### 3. Run Both Backend + Liquid Glass Dashboard
```powershell
.\scripts\run_web.ps1
```
- FastAPI Backend: `http://127.0.0.1:8000` (`/api/health`, `/api/demo`, `/api/scan`, `/api/simulate`, `/api/quarantine`)
- Next.js Dashboard: `http://localhost:3000`

### 4. Generate a Local Demo Dataset via CLI
```powershell
.\.venv\Scripts\collapseradar.exe generate-demo --out data/demo_rot --rows-per-snapshot 100000 --snapshots 6
```

---

## Cloud Deployment (Render + Vercel)

- **Backend (Render / Docker):** Build from root [`Dockerfile`](Dockerfile). Supports `PORT` and `COLLAPSERADAR_ALLOWED_ORIGINS` (comma-separated frontend URLs) plus `COLLAPSERADAR_LOW_MEMORY=1` for 512 MB free-tier instances (caps uploads at 10 MB, active temp sessions at 2, and simulator sizes cleanly).
- **Frontend (Vercel):** Root directory `web/`, set `NEXT_PUBLIC_COLLAPSERADAR_API` to your deployed FastAPI URL. Includes a built-in static fallback demo if the backend is offline.
