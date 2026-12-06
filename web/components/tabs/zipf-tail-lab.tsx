"use client";

import React from "react";
import { Play, SlidersHorizontal, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassCard } from "@/components/ui/glass-card";
import { GlossyBarTrack, ZipfCurveSvg } from "@/components/ui/glass-charts";
import type { RadarReport } from "@/lib/types";

export interface ZipfTailLabProps {
  report: RadarReport;
  selectedIndex: number;
  onSelectSnapshot: (index: number) => void;
  simPeakRot: number;
  onSimPeakRotChange: (value: number) => void;
  simRowsPerSnapshot: number;
  onSimRowsPerSnapshotChange: (value: number) => void;
  simRunning: boolean;
  simError: string | null;
  onRunSimulation: () => Promise<void>;
}

export function ZipfTailLab({
  report,
  selectedIndex,
  onSelectSnapshot,
  simPeakRot,
  onSimPeakRotChange,
  simRowsPerSnapshot,
  onSimRowsPerSnapshotChange,
  simRunning,
  simError,
  onRunSimulation,
}: ZipfTailLabProps) {

  const signals = report.snapshot_signals;
  const safeIdx =
    signals.length > 0
      ? Math.max(0, Math.min(selectedIndex, signals.length - 1))
      : 0;
  const baseSig = signals[0] ?? null;
  const selSig = signals[safeIdx] ?? null;

  const zstdBars = signals.map((s) => ({
    label: s.snapshot_id,
    value: Number(s.compressibility.mean_compression_ratio.toFixed(2)),
    displayValue: `${s.compressibility.mean_compression_ratio.toFixed(2)}x`,
    status:
      s.compressibility.mean_compression_ratio >= 9.0
        ? ("critical" as const)
        : s.compressibility.mean_compression_ratio >= 8.0
          ? ("warning" as const)
          : ("healthy" as const),
  }));

  const rankBars = signals.map((s) => ({
    label: s.snapshot_id,
    value: Number(s.semantic_spread.effective_rank.toFixed(1)),
    displayValue: s.semantic_spread.effective_rank.toFixed(1),
    status:
      s.semantic_spread.effective_rank <= 42
        ? ("critical" as const)
        : s.semantic_spread.effective_rank <= 55
          ? ("warning" as const)
          : ("healthy" as const),
  }));

  return (
    <div className="space-y-5">
      {/* Glossy SVG Log-Log Zipf Curve Overlay */}
      <GlassCard>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold tracking-tight">
              Log-Log Zipf Power-Law Decay (Baseline vs.{" "}
              <span className="font-mono text-sky-400">
                {selSig?.snapshot_id ?? "—"}
              </span>
              )
            </h2>
            <p className="text-xs text-muted-foreground">
              Hover points along the curve to compare exact rank probabilities;
              synthetic rot pulls the long tail downward.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {signals.map((s, idx) => (
              <button
                key={s.snapshot_id}
                type="button"
                onClick={() => onSelectSnapshot(idx)}
                className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] transition-colors cursor-pointer ${
                  idx === safeIdx
                    ? "border-sky-400/60 bg-sky-400/15 font-semibold text-foreground"
                    : "border-foreground/10 bg-foreground/[0.04] text-muted-foreground hover:text-foreground"
                }`}
              >
                {s.snapshot_id}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4">
          <ZipfCurveSvg
            baselineCurve={baseSig?.tail_loss.zipf_curve ?? []}
            selectedCurve={selSig?.tail_loss.zipf_curve ?? []}
            baselineLabel={baseSig?.snapshot_id ?? "S0"}
            selectedLabel={selSig?.snapshot_id ?? "Selected"}
          />
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
          <div className="rounded-xl border border-foreground/10 bg-foreground/[0.03] p-3">
            <div className="text-muted-foreground">Token Entropy</div>
            <div className="mt-1 font-mono text-sm font-bold tabular-nums">
              {selSig ? `${selSig.tail_loss.token_entropy_bits.toFixed(2)} bits` : "—"}
            </div>
          </div>
          <div className="rounded-xl border border-foreground/10 bg-foreground/[0.03] p-3">
            <div className="text-muted-foreground">Rare Survival</div>
            <div className="mt-1 font-mono text-sm font-bold tabular-nums">
              {selSig
                ? `${(selSig.tail_loss.rare_token_survival_ratio * 100).toFixed(1)}%`
                : "—"}
            </div>
          </div>
          <div className="rounded-xl border border-foreground/10 bg-foreground/[0.03] p-3">
            <div className="text-muted-foreground">Zipf Slope</div>
            <div className="mt-1 font-mono text-sm font-bold tabular-nums">
              {selSig ? selSig.tail_loss.zipf_slope.toFixed(3) : "—"}
            </div>
          </div>
          <div className="rounded-xl border border-foreground/10 bg-foreground/[0.03] p-3">
            <div className="text-muted-foreground">Vocab Size</div>
            <div className="mt-1 font-mono text-sm font-bold tabular-nums">
              {selSig ? selSig.tail_loss.vocab_size.toLocaleString() : "—"}
            </div>
          </div>
        </div>
      </GlassCard>

      {/* Glossy Zstd & Effective Rank Bars */}
      <section className="cr-row-c">
        <GlassCard>
          <h3 className="text-sm font-bold tracking-tight">
            Zstd Block Compressibility Ratio
          </h3>
          <p className="text-xs text-muted-foreground">
            Rising compression ratio (64 KB blocks @ level 3) reflects cliché
            boilerplate repetition.
          </p>
          <GlossyBarTrack
            items={zstdBars}
            maxValue={Math.max(11, ...zstdBars.map((b) => b.value))}
            activeIndex={safeIdx}
            onSelect={onSelectSnapshot}
          />
        </GlassCard>

        <GlassCard>
          <h3 className="text-sm font-bold tracking-tight">
            Semantic Effective Rank (SVD)
          </h3>
          <p className="text-xs text-muted-foreground">
            128-dim random-projection spectral rank falls as diversity
            collapses.
          </p>
          <GlossyBarTrack
            items={rankBars}
            maxValue={Math.max(70, ...rankBars.map((b) => b.value))}
            activeIndex={safeIdx}
            onSelect={onSelectSnapshot}
          />
        </GlassCard>
      </section>

      {/* Interactive "What-If" Rot Simulator */}
      <GlassCard>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <SlidersHorizontal className="h-4 w-4 text-sky-400" />
            <div>
              <h3 className="text-sm font-bold tracking-tight">
                Interactive &ldquo;What-If&rdquo; Synthetic Rot Simulator
              </h3>
              <p className="text-xs text-muted-foreground">
                Generates a fresh 6-snapshot Parquet timeline on the backend and
                updates every chart live.
              </p>
            </div>
          </div>
          <Button
            type="button"
            onClick={() => void onRunSimulation()}
            disabled={simRunning}
            className="gap-2"
          >
            {simRunning ? (
              <Sparkles className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            {simRunning ? "Simulating..." : "Run Live Simulation"}
          </Button>
        </div>

        <div className="mt-5 grid grid-cols-1 gap-5 md:grid-cols-2">
          <label className="block space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="font-semibold text-foreground">
                Peak Synthetic Rot (Month 6)
              </span>
              <span className="font-mono font-bold text-sky-400">
                {simPeakRot}%
              </span>
            </div>
            <input
              type="range"
              min={0}
              max={80}
              step={5}
              value={simPeakRot}
              onChange={(e) => onSimPeakRotChange(Number(e.target.value))}
              className="w-full accent-sky-400"
            />
          </label>

          <label className="block space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="font-semibold text-foreground">
                Rows per Snapshot
              </span>
              <span className="font-mono font-bold text-sky-400">
                {simRowsPerSnapshot.toLocaleString()}
              </span>
            </div>
            <input
              type="range"
              min={5000}
              max={50000}
              step={5000}
              value={simRowsPerSnapshot}
              onChange={(e) => onSimRowsPerSnapshotChange(Number(e.target.value))}
              className="w-full accent-sky-400"
            />
          </label>
        </div>

        {simError && (
          <p className="mt-3 text-xs font-medium text-amber-400">{simError}</p>
        )}
      </GlassCard>
    </div>
  );
}
