"""Command-line interface for CollapseRadar."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from collapseradar import __version__
from collapseradar.detectors import analyze_snapshot
from collapseradar.forecaster import evaluate_timeline
from collapseradar.generator import generate_rot_dataset
from collapseradar.ingest import discover_snapshots
from collapseradar.models import DatasetManifest, RadarReport, SnapshotSignals
from collapseradar.quarantine import quarantine_dataset

app = typer.Typer(
    name="collapseradar",
    help="CollapseRadar: Scan. Detect. Quarantine. Offline model-collapse early-warning engine.",
    no_args_is_help=True,
)
console = Console()


def _status_style(status: str) -> str:
    if status == "healthy":
        return "green"
    if status == "warning":
        return "yellow"
    return "red"


def _run_scan_pipeline(
    input_path: Path,
    text_column: str | None = None,
) -> tuple[DatasetManifest, RadarReport, int | None]:
    manifest = discover_snapshots(input_path, text_column=text_column)
    signals: list[SnapshotSignals] = []
    baseline_rare_count: int | None = None
    for snap in manifest.snapshots:
        sig = analyze_snapshot(
            snap,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
            baseline_rare_token_count=baseline_rare_count,
        )
        if baseline_rare_count is None:
            baseline_rare_count = sig.tail_loss.rare_token_count
        signals.append(sig)
    report = evaluate_timeline(manifest, signals)
    return manifest, report, baseline_rare_count


@app.command()
def version() -> None:
    """Print the installed CollapseRadar version."""
    console.print(f"collapseradar {__version__}")


@app.command("generate-demo")
def generate_demo(
    out: Annotated[
        Path,
        typer.Option("--out", "-o", help="Directory for generated demo snapshots."),
    ] = Path("data/demo_rot"),
    rows_per_snapshot: Annotated[
        int,
        typer.Option("--rows-per-snapshot", "-n", min=1, help="Number of rows per snapshot."),
    ] = 100_000,
    snapshots: Annotated[
        int,
        typer.Option("--snapshots", "-s", min=1, help="Number of monthly snapshots to generate."),
    ] = 6,
    seed: Annotated[
        int,
        typer.Option("--seed", help="Deterministic random seed."),
    ] = 42,
) -> None:
    """Generate synthetic demo dataset snapshots across model generations."""
    t0 = perf_counter()
    manifest = generate_rot_dataset(
        output_dir=out,
        rows_per_snapshot=rows_per_snapshot,
        snapshots=snapshots,
        seed=seed,
    )
    elapsed = perf_counter() - t0

    table = Table(title=f"CollapseRadar Demo Dataset ({manifest.input_path})")
    table.add_column("Snapshot", style="cyan", no_wrap=True)
    table.add_column("Rows", justify="right")
    table.add_column("Size (MB)", justify="right")
    table.add_column("Avg Len", justify="right")
    table.add_column("Ground-Truth Rot", justify="right", style="magenta")

    for snap in manifest.snapshots:
        size_mb = snap.file_size_bytes / (1024 * 1024)
        rot_pct = (
            f"{snap.ground_truth_rot_rate * 100:.1f}%"
            if snap.ground_truth_rot_rate is not None
            else "n/a"
        )
        table.add_row(
            snap.snapshot_id,
            f"{snap.row_count:,}",
            f"{size_mb:.2f}",
            f"{snap.avg_char_len:.1f}",
            rot_pct,
        )

    console.print(table)
    total_mb = manifest.total_size_bytes / (1024 * 1024)
    console.print(
        f"[green]Generated {manifest.total_rows:,} rows[/green] across "
        f"{len(manifest.snapshots)} snapshots ({total_mb:.2f} MB) in {elapsed:.2f}s."
    )


@app.command()
def scan(
    input_path: Annotated[
        Path,
        typer.Argument(help="Path to snapshot file or directory to scan."),
    ],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional path to write JSON RadarReport."),
    ] = None,
    text_column: Annotated[
        str | None,
        typer.Option("--text-column", help="Optional override for text column."),
    ] = None,
    min_health: Annotated[
        float | None,
        typer.Option(
            "--min-health",
            min=0.0,
            max=100.0,
            help="CI quality gate: fail with exit code 3 if latest health < min-health.",
        ),
    ] = None,
) -> None:
    """Scan dataset snapshots for synthetic rot and model collapse signals."""
    t0 = perf_counter()
    try:
        manifest, report, _ = _run_scan_pipeline(input_path, text_column=text_column)
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]Scan error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    elapsed = perf_counter() - t0

    table = Table(title=f"CollapseRadar Scan ({manifest.input_path})")
    table.add_column("Snapshot", style="cyan", no_wrap=True)
    table.add_column("Rows", justify="right")
    table.add_column("Entropy", justify="right")
    table.add_column("Near-Dup%", justify="right")
    table.add_column("Zstd Ratio", justify="right")
    table.add_column("Effective Rank", justify="right")
    table.add_column("Health", justify="right")
    table.add_column("Status", justify="center")

    for snap_rep, sig in zip(report.snapshots, report.snapshot_signals, strict=True):
        health = (1.0 - snap_rep.rot_score) * 100.0
        style = _status_style(snap_rep.status)
        table.add_row(
            snap_rep.meta.snapshot_id,
            f"{snap_rep.meta.row_count:,}",
            f"{sig.tail_loss.token_entropy_bits:.3f}",
            f"{sig.near_dupes.near_dup_rate * 100:.1f}%",
            f"{sig.compressibility.mean_compression_ratio:.2f}x",
            f"{sig.semantic_spread.effective_rank:.1f}",
            f"[{style}]{health:.1f}[/{style}]",
            f"[{style}]{snap_rep.status.upper()}[/{style}]",
        )

    console.print(table)

    if report.snapshots:
        first_health = (1.0 - report.snapshots[0].rot_score) * 100.0
        latest_health = (1.0 - report.snapshots[-1].rot_score) * 100.0
        steps = max(1, len(report.snapshots) - 1)
        velocity = (latest_health - first_health) / steps if len(report.snapshots) > 1 else 0.0
        overall_style = _status_style(report.overall_status)
        console.print(
            f"Overall: [{overall_style}]{report.overall_status.upper()}[/{overall_style}] | "
            f"Latest Health: [bold]{latest_health:.1f}/100[/bold] | "
            f"Drift Velocity: [bold]{velocity:+.1f} pts/snapshot[/bold] | "
            f"Scanned {manifest.total_rows:,} rows in {elapsed:.2f}s."
        )
    else:
        latest_health = 100.0

    if report.alerts:
        console.print(f"[yellow]Early-Warning Alerts ({len(report.alerts)}):[/yellow]")
        for alert in report.alerts:
            console.print(
                f"  - [{alert.severity.upper()}] {alert.snapshot_id} "
                f"({alert.signal_name}): {alert.message}"
            )
    else:
        console.print("[green]No early-warning alerts triggered.[/green]")

    if output is not None:
        resolved_out = output.resolve()
        resolved_out.parent.mkdir(parents=True, exist_ok=True)
        resolved_out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        console.print(f"Saved RadarReport JSON to [cyan]{resolved_out}[/cyan]")

    if min_health is not None and latest_health < min_health:
        console.print(
            f"[red]Quality gate failed:[/red] latest snapshot health "
            f"{latest_health:.1f} is below --min-health {min_health:.1f}."
        )
        raise typer.Exit(code=3)


@app.command()
def quarantine(
    input_path: Annotated[
        Path,
        typer.Argument(help="Path to contaminated snapshot or directory to filter."),
    ],
    out: Annotated[
        Path,
        typer.Option(
            "--out",
            "-o",
            "--output-dir",
            help="Directory for clean.parquet and quarantined.parquet outputs.",
        ),
    ] = Path("data/quarantined"),
    dedup_hamming: Annotated[
        int,
        typer.Option(
            "--dedup-hamming",
            min=0,
            max=64,
            help="SimHash Hamming distance threshold for duplicate quarantine.",
        ),
    ] = 4,
    text_column: Annotated[
        str | None,
        typer.Option("--text-column", help="Optional override for text column."),
    ] = None,
) -> None:
    """Quarantine high-rot synthetic records from a dataset snapshot."""
    t0 = perf_counter()
    try:
        manifest, before_report, baseline_rare = _run_scan_pipeline(
            input_path, text_column=text_column
        )
        result = quarantine_dataset(
            input_path=input_path,
            output_dir=out,
            dedup_hamming=dedup_hamming,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
        )
        clean_path = Path(result.output_path)
        clean_manifest = discover_snapshots(
            clean_path,
            text_column=manifest.text_column,
            category_column=manifest.category_column,
        )
        clean_sig = analyze_snapshot(
            clean_manifest.snapshots[0],
            text_column=clean_manifest.text_column,
            category_column=clean_manifest.category_column,
            baseline_rare_token_count=baseline_rare,
        )
        after_report = evaluate_timeline(clean_manifest, [clean_sig])
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]Quarantine error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    elapsed = perf_counter() - t0
    before_health = (
        (1.0 - before_report.snapshots[-1].rot_score) * 100.0 if before_report.snapshots else 100.0
    )
    after_health = (
        (1.0 - after_report.snapshots[0].rot_score) * 100.0 if after_report.snapshots else 100.0
    )
    before_dup = (
        before_report.snapshot_signals[-1].near_dupes.near_dup_rate * 100.0
        if before_report.snapshot_signals
        else 0.0
    )
    after_dup = clean_sig.near_dupes.near_dup_rate * 100.0

    table = Table(title="CollapseRadar Quarantine Recovery")
    table.add_column("Metric", style="cyan")
    table.add_column("Before", justify="right")
    table.add_column("After", justify="right")

    table.add_row(
        "Health Score", f"{before_health:.1f}/100", f"[green]{after_health:.1f}/100[/green]"
    )
    table.add_row("Near-Dup Rate", f"{before_dup:.1f}%", f"[green]{after_dup:.2f}%[/green]")
    table.add_row(
        "Rows Kept / Quarantined",
        f"{result.input_rows:,}",
        f"{result.kept_rows:,} kept / {result.quarantined_rows:,} quarantined",
    )
    console.print(table)
    console.print(
        f"[green]Quarantine complete[/green] in {elapsed:.2f}s.\n"
        f"  Clean dataset:       [cyan]{result.output_path}[/cyan]\n"
        f"  Quarantined records: [yellow]{result.quarantine_path}[/yellow]"
    )


@app.command()
def serve(
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host for the local CollapseRadar server."),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option(
            "--port",
            min=1,
            max=65535,
            envvar="PORT",
            help="Bind port for the local server (defaults to PORT env var or 8000).",
        ),
    ] = 8000,
) -> None:
    """Start the local CollapseRadar FastAPI server."""
    console.print(f"[cyan]Starting CollapseRadar API[/cyan] on http://{host}:{port}")
    uvicorn.run("collapseradar.server:app", host=host, port=port)


if __name__ == "__main__":
    app()
