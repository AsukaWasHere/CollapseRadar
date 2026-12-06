"use client";

import React, { useId, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { healthBandFromScore } from "@/components/ui/glass-card";
import type { ZipfPoint } from "@/lib/types";

export interface HealthRingGaugeProps {
  score: number;
  size?: number;
  title?: string;
  subtitle?: string;
}

/**
 * 3D-extruded glossy SVG ring gauge with animated stroke draw and status pill.
 */
export function HealthRingGauge({
  score,
  size = 188,
  title,
  subtitle,
}: HealthRingGaugeProps) {
  const uid = useId().replace(/:/g, "");
  const reducedMotion = useReducedMotion();
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  const band = healthBandFromScore(clamped);

  const strokeWidth = 18;
  const r = (size - strokeWidth * 2) / 2;
  const cx = size / 2;
  const cy = size / 2;
  const circumference = 2 * Math.PI * r;
  const dashOffset = circumference * (1 - clamped / 100);

  const tone =
    clamped >= 80
      ? { start: "#34d399", end: "#0ea5e9", glow: "rgba(52, 211, 153, 0.38)" }
      : clamped >= 65
        ? { start: "#38bdf8", end: "#6366f1", glow: "rgba(56, 189, 248, 0.36)" }
        : clamped >= 45
          ? { start: "#fbbf24", end: "#f97316", glow: "rgba(245, 158, 11, 0.38)" }
          : { start: "#fb7185", end: "#e11d48", glow: "rgba(244, 63, 94, 0.42)" };

  return (
    <div className="flex flex-col items-center">
      <div className="relative" style={{ width: size, height: size }}>
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          className="overflow-visible"
        >
          <defs>
            <linearGradient id={`ring-${uid}`} x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor={tone.start} />
              <stop offset="100%" stopColor={tone.end} />
            </linearGradient>
            <linearGradient id={`bevel-${uid}`} x1="0%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor="rgba(255,255,255,0.28)" />
              <stop offset="50%" stopColor="rgba(148,163,184,0.08)" />
              <stop offset="100%" stopColor="rgba(0,0,0,0.28)" />
            </linearGradient>
          </defs>

          {/* 3D extruded recessed outer bezel track */}
          <circle
            cx={cx}
            cy={cy}
            r={r}
            fill="none"
            stroke={`url(#bevel-${uid})`}
            strokeWidth={strokeWidth + 4}
          />
          <circle
            cx={cx}
            cy={cy}
            r={r}
            fill="none"
            stroke="currentColor"
            strokeOpacity={0.12}
            strokeWidth={strokeWidth}
          />

          {/* Active glossy arc */}
          <motion.circle
            cx={cx}
            cy={cy}
            r={r}
            fill="none"
            stroke={`url(#ring-${uid})`}
            strokeWidth={strokeWidth}
            strokeLinecap="round"
            strokeDasharray={circumference}
            initial={
              reducedMotion
                ? { strokeDashoffset: dashOffset }
                : { strokeDashoffset: circumference }
            }
            animate={{ strokeDashoffset: dashOffset }}
            transition={{ duration: reducedMotion ? 0 : 0.75, ease: [0.16, 1, 0.3, 1] }}
            transform={`rotate(-90 ${cx} ${cy})`}
            style={{ filter: `drop-shadow(0 0 10px ${tone.glow})` }}
          />

          {/* Specular inner rim highlight */}
          <circle
            cx={cx}
            cy={cy}
            r={r - strokeWidth / 2}
            fill="none"
            stroke="rgba(255,255,255,0.22)"
            strokeWidth={1}
          />
        </svg>

        <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
          {title && (
            <span className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              {title}
            </span>
          )}
          <span className="text-4xl font-extrabold tabular-nums tracking-tight">
            {clamped}
          </span>
          <span
            className={`mt-1 rounded-full border px-2.5 py-0.5 text-[10px] font-bold tracking-wider ${band.badgeClass}`}
          >
            {band.label}
          </span>
          {subtitle && (
            <span className="mt-1 text-[10px] text-muted-foreground">
              {subtitle}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

export interface GlossyBarDatum {
  label: string;
  value: number;
  displayValue: string;
  status?: "healthy" | "warning" | "critical";
}

export interface GlossyBarTrackProps {
  items: GlossyBarDatum[];
  maxValue: number;
  activeIndex: number;
  onSelect: (index: number) => void;
}

/**
 * Interactive glossy vertical pill-top bars with specular sheen and click/hover selection.
 */
export function GlossyBarTrack({
  items,
  maxValue,
  activeIndex,
  onSelect,
}: GlossyBarTrackProps) {
  const reducedMotion = useReducedMotion();
  const safeMax = Math.max(1e-6, maxValue);

  return (
    <div className="flex h-56 items-end justify-between gap-2.5 pt-6 sm:gap-4">
      {items.map((item, idx) => {
        const pct = Math.max(8, Math.min(100, (item.value / safeMax) * 100));
        const isActive = idx === activeIndex;
        const barGradient =
          item.status === "critical"
            ? "from-rose-400 via-rose-500 to-rose-600/80"
            : item.status === "warning"
              ? "from-amber-300 via-amber-400 to-orange-500/85"
              : "from-sky-300 via-sky-400 to-cyan-500/85";

        return (
          <button
            key={item.label}
            type="button"
            onClick={() => onSelect(idx)}
            onMouseEnter={() => onSelect(idx)}
            className="group flex h-full flex-1 flex-col items-center justify-end gap-2 focus:outline-none cursor-pointer"
          >
            <span
              className={`font-mono text-[11px] tabular-nums transition-opacity ${
                isActive
                  ? "font-bold text-foreground opacity-100"
                  : "text-muted-foreground opacity-75 group-hover:opacity-100"
              }`}
            >
              {item.displayValue}
            </span>
            <div className="relative flex h-36 w-full max-w-[44px] items-end justify-center rounded-full border border-foreground/10 bg-foreground/[0.04] p-1 shadow-[inset_0_1px_2px_rgba(0,0,0,0.22)]">
              <motion.div
                initial={reducedMotion ? { height: `${pct}%` } : { height: "12%" }}
                animate={{ height: `${pct}%` }}
                transition={{ duration: reducedMotion ? 0 : 0.45, ease: [0.16, 1, 0.3, 1] }}
                className={`relative w-full rounded-full bg-gradient-to-b ${barGradient} transition-all ${
                  isActive
                    ? "ring-2 ring-sky-300/80 shadow-[0_0_18px_rgba(56,189,248,0.45)]"
                    : "opacity-75 group-hover:opacity-95"
                }`}
              >
                <span
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-1 top-1 h-2 rounded-full bg-white/45"
                />
              </motion.div>
            </div>
            <span
              className={`font-mono text-[11px] transition-colors ${
                isActive ? "font-bold text-sky-400" : "text-muted-foreground"
              }`}
            >
              {item.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}

export interface PolygonSignalRadarProps {
  axes: string[];
  baselineValues: number[];
  selectedValues: number[];
  baselineLabel: string;
  selectedLabel: string;
  mode: "both" | "selected" | "baseline";
  fillArea: boolean;
}

/**
 * Interactive SVG polygon radar comparing Baseline vs. Selected snapshot retention (0-100).
 */
export function PolygonSignalRadar({
  axes,
  baselineValues,
  selectedValues,
  baselineLabel,
  selectedLabel,
  mode,
  fillArea,
}: PolygonSignalRadarProps) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const size = 260;
  const cx = size / 2;
  const cy = size / 2;
  const maxR = 84;
  const rings = [25, 50, 75, 100];
  const n = Math.max(3, axes.length);

  const pointAt = (idx: number, val: number): [number, number] => {
    const angle = (Math.PI * 2 * idx) / n - Math.PI / 2;
    const radius = (Math.max(0, Math.min(100, val)) / 100) * maxR;
    return [cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius];
  };

  const toPolyPoints = (vals: number[]): string =>
    axes.map((_, i) => pointAt(i, vals[i] ?? 0).join(",")).join(" ");

  return (
    <div className="flex flex-col items-center">
      <svg
        width="100%"
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        className="max-w-[290px] overflow-visible"
      >
        {rings.map((pct) => {
          const pts = axes
            .map((_, i) => pointAt(i, pct).join(","))
            .join(" ");
          return (
            <polygon
              key={pct}
              points={pts}
              fill="none"
              stroke="currentColor"
              strokeOpacity={pct === 100 ? 0.22 : 0.12}
              strokeDasharray={pct === 100 ? undefined : "3 3"}
            />
          );
        })}

        {axes.map((label, idx) => {
          const [ex, ey] = pointAt(idx, 100);
          const [lx, ly] = pointAt(idx, 122);
          return (
            <g key={label}>
              <line
                x1={cx}
                y1={cy}
                x2={ex}
                y2={ey}
                stroke="currentColor"
                strokeOpacity={0.16}
              />
              <text
                x={lx}
                y={ly}
                textAnchor="middle"
                dominantBaseline="middle"
                className="fill-muted-foreground text-[10px] font-semibold"
              >
                {label}
              </text>
            </g>
          );
        })}

        {(mode === "both" || mode === "baseline") && (
          <polygon
            points={toPolyPoints(baselineValues)}
            fill={fillArea ? "rgba(52, 211, 153, 0.18)" : "none"}
            stroke="#34d399"
            strokeWidth={2}
            strokeDasharray="4 3"
          />
        )}

        {(mode === "both" || mode === "selected") && (
          <polygon
            points={toPolyPoints(selectedValues)}
            fill={fillArea ? "rgba(56, 189, 248, 0.24)" : "none"}
            stroke="#38bdf8"
            strokeWidth={2.5}
          />
        )}

        {axes.map((label, idx) => {
          const [sx, sy] = pointAt(idx, selectedValues[idx] ?? 0);
          const [bx, by] = pointAt(idx, baselineValues[idx] ?? 0);
          return (
            <g
              key={`pt-${label}`}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className="cursor-pointer"
            >
              {(mode === "both" || mode === "baseline") && (
                <circle cx={bx} cy={by} r={3.5} fill="#34d399" />
              )}
              {(mode === "both" || mode === "selected") && (
                <circle
                  cx={sx}
                  cy={sy}
                  r={hoveredIdx === idx ? 5.5 : 4}
                  fill="#38bdf8"
                  stroke="#fff"
                  strokeWidth={1.2}
                />
              )}
            </g>
          );
        })}
      </svg>

      <div className="mt-1 flex flex-wrap items-center justify-center gap-4 text-[11px]">
        {(mode === "both" || mode === "baseline") && (
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
            {baselineLabel}
          </span>
        )}
        {(mode === "both" || mode === "selected") && (
          <span className="inline-flex items-center gap-1.5 text-foreground">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
            {selectedLabel}
          </span>
        )}
        {hoveredIdx !== null && (
          <span className="rounded-full border border-sky-400/40 bg-sky-400/10 px-2.5 py-0.5 font-mono text-[10px]">
            {axes[hoveredIdx]}: {(selectedValues[hoveredIdx] ?? 0).toFixed(1)}%
          </span>
        )}
      </div>
    </div>
  );
}

export interface CapsuleRowDatum {
  snapshot: string;
  organicPct: number;
  nearOnlyPct: number;
  exactPct: number;
}

export interface StackedCapsuleBarsProps {
  data: CapsuleRowDatum[];
  filter: "all" | "organic" | "near";
  activeIndex: number;
  onSelect: (index: number) => void;
}

/**
 * Glossy stacked rounded capsule bars (Organic blue, Near-Dupes orange, Exact Dupes mint).
 */
export function StackedCapsuleBars({
  data,
  filter,
  activeIndex,
  onSelect,
}: StackedCapsuleBarsProps) {
  return (
    <div className="flex h-56 items-end justify-between gap-2.5 pt-4 sm:gap-4">
      {data.map((row, idx) => {
        const isActive = idx === activeIndex;
        const showOrg = filter === "all" || filter === "organic";
        const showDup = filter === "all" || filter === "near";

        return (
          <button
            key={row.snapshot}
            type="button"
            onClick={() => onSelect(idx)}
            className="group flex h-full flex-1 flex-col items-center justify-end gap-2 focus:outline-none cursor-pointer"
          >
            <div
              className={`flex h-40 w-full max-w-[40px] flex-col justify-end gap-1 rounded-full border p-1 transition-all ${
                isActive
                  ? "border-sky-400/60 bg-foreground/[0.06] shadow-[0_0_16px_rgba(56,189,248,0.22)]"
                  : "border-foreground/10 bg-foreground/[0.03]"
              }`}
            >
              {showDup && row.exactPct > 0.5 && (
                <div
                  style={{ height: `${Math.max(6, row.exactPct)}%` }}
                  title={`Exact Dupes: ${row.exactPct.toFixed(1)}%`}
                  className="w-full rounded-full bg-gradient-to-b from-emerald-300 to-emerald-500 shadow-[inset_0_1px_1px_rgba(255,255,255,0.65)]"
                />
              )}
              {showDup && row.nearOnlyPct > 0.5 && (
                <div
                  style={{ height: `${Math.max(6, row.nearOnlyPct)}%` }}
                  title={`Near-Dupes: ${row.nearOnlyPct.toFixed(1)}%`}
                  className="w-full rounded-full bg-gradient-to-b from-amber-300 to-orange-500 shadow-[inset_0_1px_1px_rgba(255,255,255,0.65)]"
                />
              )}
              {showOrg && row.organicPct > 0.5 && (
                <div
                  style={{ height: `${Math.max(8, row.organicPct)}%` }}
                  title={`Organic Unique: ${row.organicPct.toFixed(1)}%`}
                  className="w-full rounded-full bg-gradient-to-b from-sky-300 to-blue-500 shadow-[inset_0_1px_1px_rgba(255,255,255,0.65)]"
                />
              )}
            </div>
            <span
              className={`font-mono text-[11px] ${
                isActive ? "font-bold text-sky-400" : "text-muted-foreground"
              }`}
            >
              {row.snapshot}
            </span>
          </button>
        );
      })}
    </div>
  );
}

export interface ZipfCurveSvgProps {
  baselineCurve: ZipfPoint[];
  selectedCurve: ZipfPoint[];
  baselineLabel: string;
  selectedLabel: string;
}

/**
 * Glossy SVG Log-Log Zipf Power-Law curve overlay with interactive hover crosshair.
 */
export function ZipfCurveSvg({
  baselineCurve,
  selectedCurve,
  baselineLabel,
  selectedLabel,
}: ZipfCurveSvgProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const w = 680;
  const h = 250;
  const pad = { top: 20, right: 24, bottom: 34, left: 48 };
  const plotW = w - pad.left - pad.right;
  const plotH = h - pad.top - pad.bottom;

  const allPts = [...baselineCurve, ...selectedCurve];
  if (allPts.length === 0) {
    return (
      <div className="flex h-60 items-center justify-center text-xs text-muted-foreground">
        No Zipf curve data available.
      </div>
    );
  }

  const maxLogRank = Math.max(
    1,
    ...allPts.map((p) => Math.log10(Math.max(1, p.rank))),
  );
  const minLogProb = Math.min(
    -5,
    ...allPts.map((p) => Math.log10(Math.max(1e-7, p.probability))),
  );
  const maxLogProb = Math.max(
    -1,
    ...allPts.map((p) => Math.log10(Math.max(1e-7, p.probability))),
  );

  const mapX = (rank: number) =>
    pad.left + (Math.log10(Math.max(1, rank)) / maxLogRank) * plotW;
  const mapY = (prob: number) => {
    const lp = Math.log10(Math.max(1e-7, prob));
    const norm = (lp - minLogProb) / Math.max(0.5, maxLogProb - minLogProb);
    return pad.top + (1 - norm) * plotH;
  };

  const buildPath = (pts: ZipfPoint[]): string =>
    pts
      .map(
        (p, idx) =>
          `${idx === 0 ? "M" : "L"} ${mapX(p.rank).toFixed(1)} ${mapY(p.probability).toFixed(1)}`,
      )
      .join(" ");

  const activePt =
    hoverIdx !== null ? selectedCurve[hoverIdx] ?? baselineCurve[hoverIdx] : null;
  const activeBasePt = hoverIdx !== null ? baselineCurve[hoverIdx] ?? null : null;

  return (
    <div className="relative w-full">
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="h-64 w-full overflow-visible"
        onMouseLeave={() => setHoverIdx(null)}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
          const y = pad.top + frac * plotH;
          const val = maxLogProb - frac * (maxLogProb - minLogProb);
          return (
            <g key={frac}>
              <line
                x1={pad.left}
                x2={w - pad.right}
                y1={y}
                y2={y}
                stroke="currentColor"
                strokeOpacity={0.12}
                strokeDasharray="3 3"
              />
              <text
                x={pad.left - 8}
                y={y}
                textAnchor="end"
                dominantBaseline="middle"
                className="fill-muted-foreground font-mono text-[10px]"
              >
                10^{val.toFixed(1)}
              </text>
            </g>
          );
        })}

        {[1, 10, 100, 1000].map((r) => {
          if (Math.log10(r) > maxLogRank) return null;
          const x = mapX(r);
          return (
            <text
              key={r}
              x={x}
              y={h - 10}
              textAnchor="middle"
              className="fill-muted-foreground font-mono text-[10px]"
            >
              #{r}
            </text>
          );
        })}

        <path
          d={buildPath(baselineCurve)}
          fill="none"
          stroke="#34d399"
          strokeWidth={2.2}
          strokeDasharray="5 3"
        />
        <path
          d={buildPath(selectedCurve)}
          fill="none"
          stroke="#38bdf8"
          strokeWidth={2.8}
          style={{ filter: "drop-shadow(0 0 8px rgba(56, 189, 248, 0.4))" }}
        />

        {activePt && (
          <line
            x1={mapX(activePt.rank)}
            x2={mapX(activePt.rank)}
            y1={pad.top}
            y2={pad.top + plotH}
            stroke="currentColor"
            strokeOpacity={0.3}
            strokeDasharray="3 3"
          />
        )}

        {selectedCurve.map((pt, idx) => {
          const x = mapX(pt.rank);
          const y = mapY(pt.probability);
          return (
            <circle
              key={`zipf-pt-${pt.rank}`}
              cx={x}
              cy={y}
              r={hoverIdx === idx ? 5 : 3}
              fill="#38bdf8"
              className="cursor-pointer"
              onMouseEnter={() => setHoverIdx(idx)}
            />
          );
        })}
      </svg>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
            Baseline ({baselineLabel})
          </span>
          <span className="inline-flex items-center gap-1.5 text-foreground">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
            Selected ({selectedLabel})
          </span>
        </div>

        {activePt && (
          <div className="rounded-full border border-sky-400/40 bg-sky-400/10 px-3 py-0.5 font-mono text-[11px]">
            Rank #{activePt.rank}: Selected {(activePt.probability * 100).toFixed(3)}%
            {activeBasePt
              ? ` · Baseline ${(activeBasePt.probability * 100).toFixed(3)}%`
              : ""}
          </div>
        )}
      </div>
    </div>
  );
}
