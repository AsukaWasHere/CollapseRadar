"""1,000,000-row end-to-end CollapseRadar benchmark (generate -> scan -> quarantine -> verify)."""

from __future__ import annotations

import ctypes
import shutil
import sys
from ctypes import wintypes
from pathlib import Path
from time import perf_counter

from collapseradar.detectors import analyze_snapshot
from collapseradar.forecaster import evaluate_timeline
from collapseradar.generator import generate_rot_dataset
from collapseradar.ingest import discover_snapshots
from collapseradar.models import SnapshotSignals
from collapseradar.quarantine import quarantine_dataset


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _peak_rss_mb() -> float | None:
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.K32GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        if kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return counters.PeakWorkingSetSize / (1024 * 1024)
    except Exception:
        return None
    return None


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    bench_dir = repo_root / "tmp" / "bench_1m"
    raw_dir = bench_dir / "snapshots"
    quar_dir = bench_dir / "quarantined"

    if bench_dir.exists():
        shutil.rmtree(bench_dir, ignore_errors=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    schedule = [0.0, 0.08, 0.22, 0.42, 0.62]
    rows_per_snapshot = 200_000

    try:
        # 1. Generate 1,000,000 rows (5 x 200,000)
        t_gen0 = perf_counter()
        gen_manifest = generate_rot_dataset(
            output_dir=raw_dir,
            rows_per_snapshot=rows_per_snapshot,
            snapshots=len(schedule),
            seed=42,
            rot_schedule=schedule,
        )
        t_gen = perf_counter() - t_gen0

        # 2. Out-of-core discovery
        t_disc0 = perf_counter()
        manifest = discover_snapshots(raw_dir)
        t_disc = perf_counter() - t_disc0

        # 3. Blind 4-detector scan
        t_scan0 = perf_counter()
        signals: list[SnapshotSignals] = []
        baseline_rare: int | None = None
        for snap in manifest.snapshots:
            sig = analyze_snapshot(
                snap,
                text_column=manifest.text_column,
                category_column=manifest.category_column,
                baseline_rare_token_count=baseline_rare,
            )
            if baseline_rare is None:
                baseline_rare = sig.tail_loss.rare_token_count
            signals.append(sig)
        t_scan = perf_counter() - t_scan0

        # 4. Timeline forecaster
        t_fc0 = perf_counter()
        report = evaluate_timeline(manifest, signals, run_id="bench-1m")
        t_fc_ms = (perf_counter() - t_fc0) * 1000.0

        # 5. Quarantine
        t_quar0 = perf_counter()
        quar_res = quarantine_dataset(
            input_path=raw_dir,
            output_dir=quar_dir,
            dedup_hamming=4,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
        )
        t_quar = perf_counter() - t_quar0

        # 6. Post-quarantine verification scan on clean.parquet
        clean_file = Path(quar_res.output_path)
        clean_manifest = discover_snapshots(
            clean_file,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
        )
        clean_sig = analyze_snapshot(
            clean_manifest.snapshots[0],
            text_column=clean_manifest.text_column,
            category_column=clean_manifest.category_column,
            baseline_rare_token_count=baseline_rare,
        )
        clean_report = evaluate_timeline(clean_manifest, [clean_sig], run_id="bench-1m-clean")

        disk_mb = manifest.total_size_bytes / (1024 * 1024)
        clean_mb = clean_file.stat().st_size / (1024 * 1024)
        scan_rps = manifest.total_rows / max(1e-6, t_scan)
        quar_rps = quar_res.input_rows / max(1e-6, t_quar)

        tail_ms = sum(s.tail_loss.duration_ms for s in signals)
        dupes_ms = sum(s.near_dupes.duration_ms for s in signals)
        comp_ms = sum(s.compressibility.duration_ms for s in signals)
        sem_ms = sum(s.semantic_spread.duration_ms for s in signals)

        before_health = round((1.0 - report.snapshots[-1].rot_score) * 100.0, 1)
        after_health = round((1.0 - clean_report.snapshots[0].rot_score) * 100.0, 1)
        peak_ram = _peak_rss_mb()

        print("=== CollapseRadar 1,000,000-Row Benchmark ===")
        print(
            f"Total Rows:          {manifest.total_rows:,} "
            f"({len(schedule)} x {rows_per_snapshot:,})"
        )
        print(f"Input Disk (Zstd):   {disk_mb:.2f} MB")
        print(f"Clean Output Disk:   {clean_mb:.2f} MB")
        print(f"Generate Time:       {t_gen:.2f}s ({manifest.total_rows / t_gen:,.0f} rows/sec)")
        print(f"Discover Time:       {t_disc:.3f}s")
        print(f"Blind Scan Time:     {t_scan:.2f}s ({scan_rps:,.0f} rows/sec)")
        print(f"  - Tail-Loss/Zipf:  {tail_ms:.1f} ms")
        print(f"  - Near-Dupes LSH:  {dupes_ms:.1f} ms")
        print(f"  - Zstd Compress:   {comp_ms:.1f} ms")
        print(f"  - Semantic Spread: {sem_ms:.1f} ms")
        print(f"Forecaster Time:     {t_fc_ms:.2f} ms ({len(report.alerts)} alerts)")
        print(f"Quarantine Time:     {t_quar:.2f}s ({quar_rps:,.0f} rows/sec)")
        print(
            f"Quarantine Split:    kept={quar_res.kept_rows:,} | "
            f"quarantined={quar_res.quarantined_rows:,}"
        )
        print(
            f"Health Recovery:     {before_health:.1f}/100 ({report.snapshots[-1].status}) "
            f"-> {after_health:.1f}/100 ({clean_report.snapshots[0].status})"
        )
        print(
            f"Near-Dup Recovery:   {signals[-1].near_dupes.near_dup_rate * 100:.1f}% "
            f"-> {clean_sig.near_dupes.near_dup_rate * 100:.2f}%"
        )
        if peak_ram is not None:
            print(f"Peak Working Set:    {peak_ram:.1f} MB")
        print("\nPer-Snapshot Scan Progression:")
        for snap_rep, sig, gt_rot in zip(report.snapshots, signals, schedule, strict=True):
            hs = round((1.0 - snap_rep.rot_score) * 100.0, 1)
            print(
                f"  {sig.snapshot_id} (rot={gt_rot * 100:4.0f}%): "
                f"health={hs:5.1f} | status={snap_rep.status:<8} | "
                f"H_tok={sig.tail_loss.token_entropy_bits:.3f} | "
                f"near_dup={sig.near_dupes.near_dup_rate * 100:5.1f}% | "
                f"zstd={sig.compressibility.mean_compression_ratio:5.2f}x | "
                f"eff_rank={sig.semantic_spread.effective_rank:5.1f} | "
                f"time={sig.total_duration_ms:.0f}ms"
            )
    finally:
        if bench_dir.exists():
            shutil.rmtree(bench_dir, ignore_errors=True)
        # Keep return value check clean for gen_manifest
        _ = gen_manifest


if __name__ == "__main__":
    main()
