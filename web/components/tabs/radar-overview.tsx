"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CopyCheck,
  Database,
  FileArchive,
  TrendingDown,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassCard, healthScoreFromRot } from "@/components/ui/glass-card";
import {
  GlossyBarTrack,
  HealthRingGauge,
  PolygonSignalRadar,
  StackedCapsuleBars,
} from "@/components/ui/glass-charts";
import type { RadarReport } from "@/lib/types";

export interface RadarOverviewProps {
  report: RadarReport;
  selectedIndex: number;
  onSelectSnapshot: (index: number) => void;
  onGoToQuarantine: () => void;
}

type BarMetric = "health" | "nearDup" | "zstd";
type RadarMode = "both" | "selected" | "baseline";
type CapsuleFilter = "all" | "organic" | "near";

export function RadarOverview({
  report,
  selectedIndex,
  onSelectSnapshot,
  onGoToQuarantine,
}: RadarOverviewProps) {
  const [barMetric, setBarMetric] = useState<BarMetric>("health");
  const [radarMode, setRadarMode] = useState<RadarMode>("both");
  const [fillArea, setFillArea] = useState<boolean>(true);
  const [capsuleFilter, setCapsuleFilter] = useState<CapsuleFilter>("all");

  const snapshots = report.snapshots;
  const signals = report.snapshot_signals;
  const safeIdx =
    snapshots.length > 0
      ? Math.max(0, Math.min(selectedIndex, snapshots.length - 1))
      : 0;

  const baseline = snapshots[0] ?? null;
  const selectedSnap = snapshots[safeIdx] ?? null;
  const baselineSig = signals[0] ?? null;
  const selectedSig = signals[safeIdx] ?? null;

  const baselineHealth = baseline ? healthScoreFromRot(baseline.rot_score) : 100;
  const selectedHealth = selectedSnap
    ? healthScoreFromRot(selectedSnap.rot_score)
    : 100;
  const healthDelta = selectedHealth - baselineHealth;

  const totalRows = snapshots.reduce((sum, s) => sum + s.meta.row_count, 0);
  const totalLatencyMs = signals.reduce(
    (sum, s) => sum + s.total_duration_ms,
    0,
  );

  const steps = Math.max(1, snapshots.length - 1);
  const latest = snapshots[snapshots.length - 1] ?? null;
  const latestHealth = latest ? healthScoreFromRot(latest.rot_score) : 100;
  const driftVelocity =
    snapshots.length > 1 ? (latestHealth - baselineHealth) / steps : 0;
  const etaNote =
    latestHealth < 45
      ? "Collapsed (<45)"
      : driftVelocity < -0.5
        ? `~${Math.max(1, Math.ceil((latestHealth - 45) / Math.abs(driftVelocity)))} snapshots to collapse`
        : "Trajectory stable";

  const barItems = snapshots.map((snap, idx) => {
    const sig = signals[idx];
    if (barMetric === "nearDup") {
      const pct = Number(
        ((sig?.near_dupes.near_dup_rate ?? snap.signals.duplicate_rate) * 100).toFixed(1),
      );
      return {
        label: snap.meta.snapshot_id,
        value: pct,
        displayValue: `${pct}%`,
        status: pct >= 30 ? ("critical" as const) : pct >= 12 ? ("warning" as const) : ("healthy" as const),
      };
    }
    if (barMetric === "zstd") {
      const z = Number(
        (sig?.compressibility.mean_compression_ratio ?? snap.signals.compression_ratio).toFixed(2),
      );
      return {
        label: snap.meta.snapshot_id,
        value: z,
        displayValue: `${z}x`,
        status: snap.status,
      };
    }
    const hs = healthScoreFromRot(snap.rot_score);
    return {
      label: snap.meta.snapshot_id,
      value: hs,
      displayValue: `${hs}`,
      status: snap.status,
    };
  });

  const barMax =
    barMetric === "health"
      ? 100
      : barMetric === "nearDup"
        ? Math.max(20, ...barItems.map((b) => b.value))
        : Math.max(10, ...barItems.map((b) => b.value));

  const baseEntropy = Math.max(
    0.1,
    baselineSig?.tail_loss.token_entropy_bits ?? 8.5,
  );
  const selEntropy = selectedSig?.tail_loss.token_entropy_bits ?? baseEntropy;
  const entropyDelta = selEntropy - baseEntropy;

  const baseDupPct =
    (baselineSig?.near_dupes.near_dup_rate ??
      baseline?.signals.duplicate_rate ??
      0) * 100;
  const selDupPct =
    (selectedSig?.near_dupes.near_dup_rate ??
      selectedSnap?.signals.duplicate_rate ??
      0) * 100;
  const dupDelta = selDupPct - baseDupPct;

  const baseComp = Math.max(
    1,
    baselineSig?.compressibility.mean_compression_ratio ??
      baseline?.signals.compression_ratio ??
      1,
  );
  const selComp =
    selectedSig?.compressibility.mean_compression_ratio ??
    selectedSnap?.signals.compression_ratio ??
    baseComp;
  const compDelta = selComp - baseComp;

  const baseRank = Math.max(
    1,
    baselineSig?.semantic_spread.effective_rank ?? 50,
  );
  const selRank = selectedSig?.semantic_spread.effective_rank ?? baseRank;

  const radarAxes = [
    "Tail Entropy",
    "Uniqueness",
    "Zstd Diversity",
    "Semantic Spread",
  ];
  const radarBaseline = [
    100,
    Number(Math.max(0, 100 - baseDupPct).toFixed(1)),
    100,
    100,
  ];
  const radarSelected = [
    Number(Math.min(100, (selEntropy / baseEntropy) * 100).toFixed(1)),
    Number(Math.max(0, 100 - selDupPct).toFixed(1)),
    Number(Math.min(100, (baseComp / selComp) * 100).toFixed(1)),
    Number(Math.min(100, (selRank / baseRank) * 100).toFixed(1)),
  ];

  const capsuleData = snapshots.map((snap, idx) => {
    const sig = signals[idx];
    const exactPct = (sig?.near_dupes.exact_dup_rate ?? 0) * 100;
    const nearTotalPct =
      (sig?.near_dupes.near_dup_rate ?? snap.signals.duplicate_rate) * 100;
    const nearOnlyPct = Math.max(0, nearTotalPct - exactPct);
    const organicPct = Math.max(0, 100 - nearTotalPct);
    return {
      snapshot: snap.meta.snapshot_id,
      organicPct,
      nearOnlyPct,
      exactPct,
    };
  });

  const activeCapsule = capsuleData[safeIdx];

  return (
    <div className="space-y-5">
      {/* Top Row: 3D Health Ring + Glossy Timeline Bars */}
      <section className="cr-row-a">
        <GlassCard className="flex flex-col items-center justify-between text-center">
          <div className="w-full text-left">
            <h2 className="text-sm font-bold tracking-tight">
              Dataset Health Ring
            </h2>
            <p className="text-xs text-muted-foreground">
              Snapshot{" "}
              <span className="font-mono font-semibold text-foreground">
                {selectedSnap?.meta.snapshot_id ?? "—"}
              </span>
            </p>
          </div>

          <div className="my-3">
            <HealthRingGauge
              score={selectedHealth}
              title="Health"
              subtitle={`Drift ${driftVelocity >= 0 ? "+" : ""}${driftVelocity.toFixed(1)} pts/snap`}
            />
          </div>

          <div className="flex w-full items-center justify-between border-t border-foreground/10 pt-3 text-xs">
            <span className="text-muted-foreground">vs. Snapshot 0 baseline</span>
            <span
              className={`cr-delta-pill ${healthDelta >= -5 ? "good" : "bad"}`}
            >
              {healthDelta >= 0 ? "+" : ""}
              {healthDelta} pts
            </span>
          </div>
          <div className="mt-1.5 w-full text-left text-[11px] text-muted-foreground">
            {etaNote}
          </div>
        </GlassCard>

        <GlassCard className="flex flex-col justify-between">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold tracking-tight">
                Snapshot Timeline Bars
              </h2>
              <p className="text-xs text-muted-foreground">
                Hover or click any pill column to inspect that snapshot across
                all panels.
              </p>
            </div>

            <div className="inline-flex rounded-full border border-foreground/10 bg-foreground/[0.04] p-0.5 text-[11px]">
              {(
                [
                  ["health", "Health"],
                  ["nearDup", "Near-Dup %"],
                  ["zstd", "Zstd Ratio"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setBarMetric(key)}
                  className={`rounded-full px-3 py-1 font-semibold transition-colors cursor-pointer ${
                    barMetric === key
                      ? "bg-sky-400/20 text-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <GlossyBarTrack
            items={barItems}
            maxValue={barMax}
            activeIndex={safeIdx}
            onSelect={onSelectSnapshot}
          />
        </GlassCard>
      </section>

      {/* Middle Row: 4 KPI Reading Tiles */}
      <section className="cr-grid-4">
        <GlassCard tilt>
          <div className="flex items-start justify-between">
            <span className="text-xs font-semibold text-muted-foreground">
              Rows Scanned
            </span>
            <span className="cr-icon-chip text-sky-400">
              <Database className="h-4 w-4" />
            </span>
          </div>
          <div className="mt-2 text-2xl font-extrabold tabular-nums tracking-tight">
            {totalRows.toLocaleString()}
          </div>
          <div className="mt-2 flex items-center justify-between text-[11px]">
            <span className="text-muted-foreground">
              {snapshots.length} snapshots
            </span>
            <span className="cr-delta-pill good">
              {totalLatencyMs > 0 ? `${totalLatencyMs.toFixed(0)} ms` : "cached"}
            </span>
          </div>
        </GlassCard>

        <GlassCard tilt>
          <div className="flex items-start justify-between">
            <span className="text-xs font-semibold text-muted-foreground">
              Tail Entropy (bits)
            </span>
            <span className="cr-icon-chip text-emerald-400">
              <TrendingDown className="h-4 w-4" />
            </span>
          </div>
          <div className="mt-2 text-2xl font-extrabold tabular-nums tracking-tight">
            {selEntropy.toFixed(3)}
          </div>
          <div className="mt-2 flex items-center justify-between text-[11px]">
            <span className="text-muted-foreground">vs. baseline</span>
            <span
              className={`cr-delta-pill ${entropyDelta >= -0.15 ? "good" : "bad"}`}
            >
              {entropyDelta >= 0 ? "+" : ""}
              {entropyDelta.toFixed(3)}
            </span>
          </div>
        </GlassCard>

        <GlassCard tilt>
          <div className="flex items-start justify-between">
            <span className="text-xs font-semibold text-muted-foreground">
              Near-Dupe Storm %
            </span>
            <span className="cr-icon-chip text-amber-400">
              <CopyCheck className="h-4 w-4" />
            </span>
          </div>
          <div className="mt-2 text-2xl font-extrabold tabular-nums tracking-tight">
            {selDupPct.toFixed(1)}%
          </div>
          <div className="mt-2 flex items-center justify-between text-[11px]">
            <span className="text-muted-foreground">vs. baseline</span>
            <span
              className={`cr-delta-pill ${dupDelta <= 5 ? "good" : "bad"}`}
            >
              {dupDelta >= 0 ? "+" : ""}
              {dupDelta.toFixed(1)}%
            </span>
          </div>
        </GlassCard>

        <GlassCard tilt>
          <div className="flex items-start justify-between">
            <span className="text-xs font-semibold text-muted-foreground">
              Zstd Ratio
            </span>
            <span className="cr-icon-chip text-sky-400">
              <FileArchive className="h-4 w-4" />
            </span>
          </div>
          <div className="mt-2 text-2xl font-extrabold tabular-nums tracking-tight">
            {selComp.toFixed(2)}x
          </div>
          <div className="mt-2 flex items-center justify-between text-[11px]">
            <span className="text-muted-foreground">vs. baseline</span>
            <span
              className={`cr-delta-pill ${compDelta <= 0.6 ? "good" : "bad"}`}
            >
              {compDelta >= 0 ? "+" : ""}
              {compDelta.toFixed(2)}x
            </span>
          </div>
        </GlassCard>
      </section>

      {/* Bottom Row: 4-Signal Polygon Radar + Stacked Composition Capsules */}
      <section className="cr-row-c">
        <GlassCard>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold tracking-tight">
                4-Signal Rot Radar
              </h2>
              <p className="text-xs text-muted-foreground">
                Normalized health retention vs. Snapshot 0.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <div className="inline-flex rounded-full border border-foreground/10 bg-foreground/[0.04] p-0.5 text-[11px]">
                {(
                  [
                    ["both", "Both"],
                    ["selected", "Selected"],
                    ["baseline", "Baseline"],
                  ] as const
                ).map(([m, lbl]) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setRadarMode(m)}
                    className={`rounded-full px-2.5 py-0.5 font-semibold cursor-pointer ${
                      radarMode === m
                        ? "bg-sky-400/20 text-foreground"
                        : "text-muted-foreground"
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
              <label className="inline-flex items-center gap-1.5 text-[11px] font-medium text-muted-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={fillArea}
                  onChange={(e) => setFillArea(e.target.checked)}
                  className="accent-sky-400"
                />
                Fill area
              </label>
            </div>
          </div>

          <div className="mt-3">
            <PolygonSignalRadar
              axes={radarAxes}
              baselineValues={radarBaseline}
              selectedValues={radarSelected}
              baselineLabel={baseline?.meta.snapshot_id ?? "S0"}
              selectedLabel={selectedSnap?.meta.snapshot_id ?? "Selected"}
              mode={radarMode}
              fillArea={fillArea}
            />
          </div>
        </GlassCard>

        <GlassCard className="flex flex-col justify-between">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold tracking-tight">
                Row Composition Stacked Capsules
              </h2>
              <p className="text-xs text-muted-foreground">
                Organic vs. SimHash near-clones &amp; exact duplicates.
              </p>
            </div>

            <select
              aria-label="Filter row composition"
              value={capsuleFilter}
              onChange={(e) =>
                setCapsuleFilter(e.target.value as CapsuleFilter)
              }
              className="rounded-full border border-foreground/15 bg-background/60 px-3 py-1 text-[11px] font-semibold text-foreground focus:outline-none"
            >
              <option value="all">All</option>
              <option value="organic">Organic</option>
              <option value="near">Near-Dupes</option>
            </select>
          </div>

          <StackedCapsuleBars
            data={capsuleData}
            filter={capsuleFilter}
            activeIndex={safeIdx}
            onSelect={onSelectSnapshot}
          />

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-foreground/10 pt-3 text-[11px]">
            <div className="flex items-center gap-3">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
                Organic{" "}
                <strong className="font-mono">
                  {activeCapsule ? `${activeCapsule.organicPct.toFixed(1)}%` : "—"}
                </strong>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
                Near-Dupes{" "}
                <strong className="font-mono">
                  {activeCapsule ? `${activeCapsule.nearOnlyPct.toFixed(1)}%` : "—"}
                </strong>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
                Exact{" "}
                <strong className="font-mono">
                  {activeCapsule ? `${activeCapsule.exactPct.toFixed(1)}%` : "—"}
                </strong>
              </span>
            </div>
          </div>
        </GlassCard>
      </section>

      {/* Early-Warning Alert Banner */}
      <GlassCard className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-400" />
            <h3 className="text-sm font-bold tracking-tight">
              Early-Warning Alerts ({report.alerts.length})
            </h3>
          </div>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={onGoToQuarantine}
            className="gap-1.5"
          >
            Go to Quarantine
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        {report.alerts.length === 0 ? (
          <p className="mt-2 text-xs text-muted-foreground">
            No early-warning collapse thresholds crossed in this dataset.
          </p>
        ) : (
          <div className="mt-3 grid grid-cols-1 gap-2.5 md:grid-cols-2">
            {report.alerts.map((alert) => (
              <div
                key={alert.alert_id}
                className="flex items-start justify-between gap-3 rounded-xl border border-foreground/10 bg-foreground/[0.03] p-3 text-xs"
              >
                <div>
                  <div className="font-mono font-semibold">
                    {alert.snapshot_id} · {alert.signal_name}
                  </div>
                  <p className="mt-1 text-muted-foreground">{alert.message}</p>
                </div>
                <span
                  className={`cr-delta-pill shrink-0 uppercase ${
                    alert.severity === "low" ? "good" : "bad"
                  }`}
                >
                  {alert.severity}
                </span>
              </div>
            ))}
          </div>
        )}
      </GlassCard>
    </div>
  );
}
