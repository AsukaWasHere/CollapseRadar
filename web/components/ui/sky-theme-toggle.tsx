"use client";

import React from "react";
import { motion, useReducedMotion } from "motion/react";

export interface SkyThemeToggleProps {
  isDark: boolean;
  onToggle: () => void;
}

const STARS: ReadonlyArray<{
  cx: number;
  cy: number;
  r: number;
  delay: number;
}> = [
  { cx: 9, cy: 10, r: 1.05, delay: 0 },
  { cx: 26, cy: 9, r: 1.25, delay: 0.45 },
  { cx: 28, cy: 20, r: 0.9, delay: 0.9 },
  { cx: 10, cy: 25, r: 0.95, delay: 0.25 },
];

const SUN_RAYS: ReadonlyArray<number> = [0, 45, 90, 135, 180, 225, 270, 315];

/**
 * Circular animated sky toggle: deep navy night sky with twinkling stars + pale-yellow
 * crescent moon setting along a curved arc as a hollow-ring orange sun rises in blue sky.
 */
export function SkyThemeToggle({ isDark, onToggle }: SkyThemeToggleProps) {
  const reducedMotion = useReducedMotion();
  const arcDuration = reducedMotion ? 0 : 1.45;
  const arcEase: [number, number, number, number] = [0.4, 0, 0.2, 1];

  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
      title={isDark ? "Switch to light mode" : "Switch to dark mode"}
      className="cr-sky-toggle-vt relative h-9 w-9 shrink-0 overflow-hidden rounded-full border border-white/25 shadow-[inset_0_1px_1px_rgba(255,255,255,0.45),0_4px_12px_rgba(15,23,42,0.30)] transition-transform duration-200 hover:scale-105 active:scale-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 cursor-pointer"
    >
      {/* Night sky gradient */}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "linear-gradient(180deg, #0b1120 0%, #1e1b4b 62%, #312e81 100%)",
          opacity: isDark ? 1 : 0,
          transition: reducedMotion ? "none" : "opacity 1250ms ease",
        }}
      />

      {/* Day sky gradient */}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "linear-gradient(180deg, #0ea5e9 0%, #38bdf8 55%, #bae6fd 100%)",
          opacity: isDark ? 0 : 1,
          transition: reducedMotion ? "none" : "opacity 1250ms ease",
        }}
      />

      {/* 4 Soft twinkling stars (Night) */}
      <svg
        aria-hidden="true"
        viewBox="0 0 36 36"
        className="pointer-events-none absolute inset-0 h-full w-full"
        style={{
          opacity: isDark ? 1 : 0,
          transition: reducedMotion ? "none" : "opacity 900ms ease",
        }}
      >
        {STARS.map((star, idx) => (
          <motion.circle
            key={`star-${idx}`}
            cx={star.cx}
            cy={star.cy}
            r={star.r}
            fill="#fef9c3"
            animate={
              reducedMotion || !isDark
                ? { opacity: isDark ? 0.9 : 0, scale: 1 }
                : { opacity: [0.45, 1, 0.55], scale: [0.85, 1.18, 0.9] }
            }
            transition={{
              duration: 2.4,
              repeat: reducedMotion || !isDark ? 0 : Infinity,
              delay: star.delay,
              ease: "easeInOut",
            }}
            style={{ filter: "drop-shadow(0 0 2px rgba(254, 249, 195, 0.85))" }}
          />
        ))}
      </svg>

      {/* Crescent Moon on lower orbital pivot (sets down-left when switching to Day) */}
      <motion.div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 flex items-center justify-center"
        style={{ transformOrigin: "18px 44px" }}
        initial={false}
        animate={{
          rotate: isDark ? 0 : -72,
          opacity: isDark ? 1 : 0,
          scale: isDark ? 1 : 0.82,
        }}
        transition={{ duration: arcDuration, ease: arcEase }}
      >
        <svg
          width="17"
          height="17"
          viewBox="0 0 24 24"
          fill="none"
          style={{ filter: "drop-shadow(0 0 4px rgba(254, 240, 138, 0.45))" }}
        >
          <path
            d="M20.2 14.4A8.5 8.5 0 0 1 9.6 3.8a8.5 8.5 0 1 0 10.6 10.6Z"
            fill="#fef08a"
            stroke="#fde047"
            strokeWidth="1.2"
            strokeLinejoin="round"
          />
        </svg>
      </motion.div>

      {/* Hollow-Ring Orange Sun + 8 Rounded Rays on lower orbital pivot (rises from bottom-right) */}
      <motion.div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 flex items-center justify-center"
        style={{ transformOrigin: "18px 44px" }}
        initial={false}
        animate={{
          rotate: isDark ? 72 : 0,
          opacity: isDark ? 0 : 1,
          scale: isDark ? 0.78 : 1,
        }}
        transition={{ duration: arcDuration, ease: arcEase }}
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          style={{ filter: "drop-shadow(0 0 4px rgba(251, 146, 60, 0.45))" }}
        >
          <circle
            cx="12"
            cy="12"
            r="4.2"
            fill="#fff7ed"
            fillOpacity="0.22"
            stroke="#fb923c"
            strokeWidth="2.1"
          />
          {SUN_RAYS.map((deg) => (
            <line
              key={deg}
              x1="12"
              y1="3.1"
              x2="12"
              y2="5.1"
              stroke="#fb923c"
              strokeWidth="2.1"
              strokeLinecap="round"
              transform={`rotate(${deg} 12 12)`}
            />
          ))}
        </svg>
      </motion.div>

      {/* Subtle top glass specular rim */}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 rounded-full"
        style={{
          background:
            "linear-gradient(155deg, rgba(255,255,255,0.34) 0%, rgba(255,255,255,0.04) 45%, transparent 70%)",
        }}
      />
    </button>
  );
}
