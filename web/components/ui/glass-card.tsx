"use client";

import React from "react";
import { cn } from "@/lib/utils";

export interface GlassCardProps extends React.HTMLAttributes<HTMLDivElement> {
  tilt?: boolean;
  children: React.ReactNode;
}

/**
 * Interactive Liquid Glass card surface supporting cursor spotlights,
 * optional 3D tilt (.lg-tilt-card), and tap-origin glass ripples (.lg-tap-box).
 */
export function GlassCard({
  tilt = false,
  className,
  children,
  ...rest
}: GlassCardProps) {
  return (
    <div
      data-cr-interactive="true"
      data-cr-tilt={tilt ? "true" : undefined}
      className={cn(
        "cr-card cr-tap-box",
        tilt ? "lg-tilt-card lg-tap-box" : "lg-spotlight lg-tap-box",
        "rounded-2xl p-5",
        className,
      )}
      {...rest}
    >
      <div aria-hidden="true" className="lg-ripple-layer" />
      <div className="relative z-[3]">{children}</div>
    </div>
  );
}

export function healthScoreFromRot(rotScore: number): number {
  return Math.max(0, Math.min(100, Math.round((1 - rotScore) * 100)));
}

export function healthBandFromScore(score: number): {
  label: "HEALTHY" | "WATCH" | "WARNING" | "CRITICAL";
  badgeClass: string;
} {
  if (score >= 80) {
    return {
      label: "HEALTHY",
      badgeClass:
        "border-emerald-500/30 bg-emerald-500/10 text-emerald-500 dark:text-emerald-400",
    };
  }
  if (score >= 65) {
    return {
      label: "WATCH",
      badgeClass:
        "border-sky-500/30 bg-sky-500/10 text-sky-600 dark:text-sky-400",
    };
  }
  if (score >= 45) {
    return {
      label: "WARNING",
      badgeClass:
        "border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-400",
    };
  }
  return {
    label: "CRITICAL",
    badgeClass:
      "border-rose-500/35 bg-rose-500/15 text-rose-600 dark:text-rose-400",
  };
}
