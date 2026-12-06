"use client";

import React from "react";
import { CopyCheck, Fingerprint } from "lucide-react";
import { GlassCard } from "@/components/ui/glass-card";
import { StackedCapsuleBars } from "@/components/ui/glass-charts";
import type { RadarReport } from "@/lib/types";

export interface DupeStormViewProps {
  report: RadarReport;
  selectedIndex: number;
  onSelectSnapshot: (index: number) => void;
}

export function DupeStormView({
  report,
  selectedIndex,
  onSelectSnapshot,
}: DupeStormViewProps) {
  const signals = report.snapshot_signals;
  const safeIdx =
    signals.length > 0
      ? Math.max(0, Math.min(selectedIndex, signals.length - 1))
      : 0;

  const selectedSig = signals[safeIdx] ?? null;
  const displaySig =
    selectedSig && selectedSig.near_dupes.top_clusters.length > 0
      ? selectedSig
      : ([...signals]
          .reverse()
          .find((s) => s.near_dupes.top_clusters.length > 0) ?? selectedSig);

  const capsuleData = signals.map((s) => {
    const exactPct = s.near_dupes.exact_dup_rate * 100;
    const nearTotalPct = s.near_dupes.near_dup_rate * 100;
    return {
      snapshot: s.snapshot_id,
      organicPct: Math.max(0, 100 - nearTotalPct),
      nearOnlyPct: Math.max(0, nearTotalPct - exactPct),
      exactPct,
    };
  });

  const clusters = displaySig?.near_dupes.top_clusters ?? [];

  return (
    <div className="space-y-5">
      <GlassCard>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold tracking-tight">
              Exact vs. SimHash Near-Duplicate Storm Trajectory
            </h2>
            <p className="text-xs text-muted-foreground">
              64-bit word-shingle SimHash with 4 &times; 16-bit LSH banding
              (Hamming distance &le; 4 bits).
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

        <div className="mt-2">
          <StackedCapsuleBars
            data={capsuleData}
            filter="all"
            activeIndex={safeIdx}
            onSelect={onSelectSnapshot}
          />
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-foreground/10 pt-3 text-xs">
          <div className="flex items-center gap-4">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
              Organic Unique
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
              Near-Dup Clones
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
              Exact Duplicates
            </span>
          </div>
          {displaySig && (
            <span className="font-mono text-muted-foreground">
              {displaySig.snapshot_id}:{" "}
              <strong className="text-foreground">
                {(displaySig.near_dupes.near_dup_rate * 100).toFixed(1)}%
              </strong>{" "}
              near-dup · {displaySig.near_dupes.cluster_count.toLocaleString()}{" "}
              clusters · max {displaySig.near_dupes.largest_cluster_size.toLocaleString()}{" "}
              rows
            </span>
          )}
        </div>
      </GlassCard>

      {/* Cluster Sample Cards */}
      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <CopyCheck className="h-4 w-4 text-sky-400" />
          <h3 className="text-sm font-bold tracking-tight">
            Captured Near-Duplicate Cluster Samples (
            <span className="font-mono">{displaySig?.snapshot_id ?? "—"}</span>)
          </h3>
        </div>

        {clusters.length === 0 ? (
          <GlassCard>
            <p className="text-sm text-muted-foreground">
              No duplicate clusters exceeded threshold in this snapshot. Select
              a later snapshot with higher rot to inspect paraphrase pairs.
            </p>
          </GlassCard>
        ) : (
          <div className="space-y-4">
            {clusters.map((cluster) => (
              <GlassCard key={cluster.cluster_id} className="p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-bold">
                    <Fingerprint className="h-4 w-4 text-sky-400" />
                    <span>Cluster #{cluster.cluster_id + 1}</span>
                  </div>
                  <div className="flex items-center gap-2 font-mono text-[11px]">
                    <span className="cr-delta-pill bad">
                      {cluster.cluster_size.toLocaleString()} rows
                    </span>
                    <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-sky-500 dark:text-sky-400">
                      Hamming {cluster.estimated_hamming} bits
                    </span>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-xl border border-foreground/10 bg-foreground/[0.03] p-3">
                    <div className="text-[11px] font-bold uppercase tracking-wide text-emerald-500 dark:text-emerald-400">
                      Canonical Text
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-foreground/90">
                      {cluster.representative_text}
                    </p>
                  </div>
                  <div className="rounded-xl border border-foreground/10 bg-foreground/[0.03] p-3">
                    <div className="text-[11px] font-bold uppercase tracking-wide text-rose-500 dark:text-rose-400">
                      Reworded Near-Duplicate Clone
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-foreground/90">
                      {cluster.near_duplicate_text}
                    </p>
                  </div>
                </div>
              </GlassCard>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
