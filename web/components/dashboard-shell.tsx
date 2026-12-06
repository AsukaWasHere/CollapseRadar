"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  AlertTriangle,
  CopyCheck,
  Radar,
  RefreshCw,
  ShieldCheck,
  SunMedium,
  TrendingDown,
} from "lucide-react";
import {
  LiquidGlassTabs,
  type LiquidGlassTabItem,
} from "@/components/ui/liquid-glass-tabs";
import { GlassCard } from "@/components/ui/glass-card";
import { GlassFold, type GlassFoldProps } from "@/components/ui/glass-fold";
import { SkyThemeToggle } from "@/components/ui/sky-theme-toggle";
import { Button } from "@/components/ui/button";
import { DupeStormView } from "@/components/tabs/dupe-storm-view";
import { QuarantineLab } from "@/components/tabs/quarantine-lab";
import { RadarOverview } from "@/components/tabs/radar-overview";
import { ZipfTailLab } from "@/components/tabs/zipf-tail-lab";
import {
  getDemo,
  getHealth,
  runQuarantine,
  scanFiles,
  simulateRot,
} from "@/lib/api";
import { runOrganicThemeTransition } from "@/lib/theme-transition";
import {
  FALLBACK_DEMO_REPORT,
  FALLBACK_DEMO_SESSION_ID,
} from "@/lib/fallback-demo";
import type {
  HealthResponse,
  QuarantineResponse,
  RadarReport,
  ScanResponse,
} from "@/lib/types";

export type RadarTabId = "radar" | "zipf" | "dupes" | "quarantine";

const INTERACTIVE_SELECTOR =
  "[data-cr-interactive='true'], .cr-card, .cr-tap-box, .lg-spotlight, .lg-tilt-card, .lg-tap-box";

function isFormOrSelectionTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (
    target.closest(
      "input, textarea, select, option, [contenteditable='true'], [role='slider']",
    )
  ) {
    return true;
  }
  const sel = window.getSelection();
  return Boolean(sel && sel.toString().length > 0);
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const DARK_FOLD_PRESET: GlassFoldProps = {
  lightMode: false,
  color1: "#1e3cc8",
  color2: "#06081e",
  color3: "#96d7ff",
  scale: 1.0,
  angle: 0.6,
  speed: 0.5,
  noise: 0.12,
};

const LIGHT_FOLD_PRESET: GlassFoldProps = {
  lightMode: true,
  color1: "#3b82f6",
  color2: "#e8f3ff",
  color3: "#ffffff",
  scale: 1.35,
  angle: -0.55,
  speed: 0.4,
  noise: 0.06,
};

export function DashboardShell() {
  const [activeTab, setActiveTab] = useState<RadarTabId>("radar");
  const [isDark, setIsDark] = useState<boolean>(true);
  const [brightness, setBrightness] = useState<number>(1.0);
  const reducedMotion = useReducedMotion();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthOffline, setHealthOffline] = useState<boolean>(false);
  const [report, setReport] = useState<RadarReport>(FALLBACK_DEMO_REPORT);
  const [sessionId, setSessionId] = useState<string | null>(
    FALLBACK_DEMO_SESSION_ID,
  );
  const [isOfflineFallback, setIsOfflineFallback] = useState<boolean>(false);
  const [selectedSnapshotIndex, setSelectedSnapshotIndex] = useState<number>(
    Math.max(0, FALLBACK_DEMO_REPORT.snapshots.length - 1),
  );
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Persistent Quarantine Lab state across tab switches
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [textColumn, setTextColumn] = useState<string>("");
  const [isScanning, setIsScanning] = useState<boolean>(false);
  const [scanError, setScanError] = useState<string | null>(null);

  const [dedupHamming, setDedupHamming] = useState<number>(4);
  const [isQuarantining, setIsQuarantining] = useState<boolean>(false);
  const [quarantineError, setQuarantineError] = useState<string | null>(null);
  const [quarantineResult, setQuarantineResult] =
    useState<QuarantineResponse | null>(null);

  // Persistent "What-If" Rot Simulator state across tab switches
  const [simPeakRot, setSimPeakRot] = useState<number>(60);
  const [simRowsPerSnapshot, setSimRowsPerSnapshot] = useState<number>(10_000);
  const [simRunning, setSimRunning] = useState<boolean>(false);
  const [simError, setSimError] = useState<string | null>(null);

  const navBarRef = useRef<HTMLElement>(null);
  const activeHoverRef = useRef<HTMLElement | null>(null);
  const activePressRef = useRef<HTMLElement | null>(null);

  const applyInitialFetch = useCallback((signal: AbortSignal) => {
    void Promise.allSettled([getHealth(signal), getDemo(signal)]).then(
      ([healthRes, demoRes]) => {
        if (signal.aborted) return;

        if (healthRes.status === "fulfilled") {
          setHealth(healthRes.value);
          setHealthOffline(false);
        } else {
          setHealth(null);
          setHealthOffline(true);
        }

        if (demoRes.status === "fulfilled") {
          setSessionId(demoRes.value.session_id);
          setReport(demoRes.value.report);
          setSelectedSnapshotIndex(
            Math.max(0, demoRes.value.report.snapshots.length - 1),
          );
          setIsOfflineFallback(false);
          setLoadError(null);
          setQuarantineResult(null);
          setQuarantineError(null);
        } else {
          const reason: unknown = demoRes.reason;
          setSessionId(FALLBACK_DEMO_SESSION_ID);
          setReport(FALLBACK_DEMO_REPORT);
          setSelectedSnapshotIndex(
            Math.max(0, FALLBACK_DEMO_REPORT.snapshots.length - 1),
          );
          setIsOfflineFallback(true);
          setLoadError(
            reason instanceof Error
              ? reason.message
              : "Unable to connect to CollapseRadar backend.",
          );
          setQuarantineResult(null);
          setQuarantineError(null);
        }

        setLoading(false);
      },
    );
  }, []);

  const handleRetry = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    const controller = new AbortController();
    applyInitialFetch(controller.signal);
  }, [applyInitialFetch]);

  useEffect(() => {
    const controller = new AbortController();
    applyInitialFetch(controller.signal);
    return () => controller.abort();
  }, [applyInitialFetch]);

  const handleScanOrSimUpdate = useCallback((result: ScanResponse) => {
    setSessionId(result.session_id);
    setReport(result.report);
    setSelectedSnapshotIndex(
      Math.max(0, result.report.snapshots.length - 1),
    );
    setIsOfflineFallback(false);
    setLoadError(null);
    setQuarantineResult(null);
    setQuarantineError(null);
  }, []);

  const handleScanUpload = useCallback(async () => {
    if (uploadFiles.length === 0) return;
    setIsScanning(true);
    setScanError(null);
    try {
      const result = await scanFiles(uploadFiles, {
        textColumn: textColumn.trim() || undefined,
      });
      handleScanOrSimUpdate(result);
    } catch (err) {
      setScanError(
        err instanceof Error ? err.message : "Failed to scan uploaded files.",
      );
    } finally {
      setIsScanning(false);
    }
  }, [uploadFiles, textColumn, handleScanOrSimUpdate]);

  const handleRunQuarantine = useCallback(async () => {
    if (!sessionId || isOfflineFallback) {
      setQuarantineError(
        "Connect the live CollapseRadar backend to run quarantine and export clean.parquet.",
      );
      return;
    }
    setIsQuarantining(true);
    setQuarantineError(null);
    try {
      const res = await runQuarantine({
        session_id: sessionId,
        dedup_hamming: dedupHamming,
      });
      setQuarantineResult(res);
    } catch (err) {
      setQuarantineError(
        err instanceof Error ? err.message : "Quarantine operation failed.",
      );
    } finally {
      setIsQuarantining(false);
    }
  }, [sessionId, isOfflineFallback, dedupHamming]);

  const handleRunSimulation = useCallback(async () => {
    setSimRunning(true);
    setSimError(null);
    const p = simPeakRot / 100;
    const schedule = [
      0,
      Number((p * 0.08).toFixed(3)),
      Number((p * 0.22).toFixed(3)),
      Number((p * 0.45).toFixed(3)),
      Number((p * 0.72).toFixed(3)),
      Number(p.toFixed(3)),
    ];
    try {
      const result = await simulateRot({
        rows_per_snapshot: simRowsPerSnapshot,
        rot_schedule: schedule,
        seed: 42,
      });
      handleScanOrSimUpdate(result);
    } catch (err) {
      setSimError(
        err instanceof Error
          ? err.message
          : "Simulation failed. Ensure FastAPI backend is running.",
      );
    } finally {
      setSimRunning(false);
    }
  }, [simPeakRot, simRowsPerSnapshot, handleScanOrSimUpdate]);

  const toggleTheme = useCallback(() => {
    const next = !isDark;
    runOrganicThemeTransition(() => {
      const root = document.documentElement;
      if (next) {
        root.classList.add("dark");
        root.setAttribute("data-theme", "dark");
        root.style.colorScheme = "dark";
      } else {
        root.classList.remove("dark");
        root.setAttribute("data-theme", "light");
        root.style.colorScheme = "light";
      }
      setIsDark(next);
    });
  }, [isDark]);

  const handleNavbarPointerMove = useCallback(
    (e: React.PointerEvent<HTMLElement>) => {
      const bar = navBarRef.current;
      if (!bar || prefersReducedMotion()) return;
      const rect = bar.getBoundingClientRect();
      bar.style.setProperty("--lg-x", `${e.clientX - rect.left}px`);
      bar.style.setProperty("--lg-y", `${e.clientY - rect.top}px`);
    },
    [],
  );

  const clearHoverCard = useCallback(() => {
    const prev = activeHoverRef.current;
    if (!prev) return;
    prev.removeAttribute("data-hover");
    prev.style.setProperty("--tilt-x", "0deg");
    prev.style.setProperty("--tilt-y", "0deg");
    activeHoverRef.current = null;
  }, []);

  const handleRootPointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (prefersReducedMotion()) return;
      const target =
        e.target instanceof HTMLElement
          ? e.target.closest<HTMLElement>(INTERACTIVE_SELECTOR)
          : null;

      if (activeHoverRef.current && activeHoverRef.current !== target) {
        clearHoverCard();
      }
      if (!target) return;

      const rect = target.getBoundingClientRect();
      const lx = e.clientX - rect.left;
      const ly = e.clientY - rect.top;
      target.setAttribute("data-hover", "true");
      target.style.setProperty("--mx", `${lx}px`);
      target.style.setProperty("--my", `${ly}px`);
      target.style.setProperty("--hx", `${lx}px`);
      target.style.setProperty("--hy", `${ly}px`);

      const shouldTilt =
        target.dataset.crTilt === "true" ||
        target.classList.contains("lg-tilt-card");
      if (shouldTilt && rect.width > 0 && rect.height > 0) {
        const nx = (lx / rect.width - 0.5) * 2;
        const ny = (ly / rect.height - 0.5) * 2;
        target.style.setProperty("--tilt-x", `${(-ny * 3.2).toFixed(2)}deg`);
        target.style.setProperty("--tilt-y", `${(nx * 3.2).toFixed(2)}deg`);
      }
      activeHoverRef.current = target;
    },
    [clearHoverCard],
  );

  const handleRootPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (prefersReducedMotion() || isFormOrSelectionTarget(e.target)) return;
      const card =
        e.target instanceof HTMLElement
          ? e.target.closest<HTMLElement>(INTERACTIVE_SELECTOR)
          : null;
      if (!card) return;

      card.style.setProperty("--tap-scale", "0.985");
      activePressRef.current = card;

      const rippleLayer = card.querySelector<HTMLElement>(".lg-ripple-layer");
      if (!rippleLayer) return;

      const rect = card.getBoundingClientRect();
      const lx = e.clientX - rect.left;
      const ly = e.clientY - rect.top;
      const maxRadius = Math.hypot(
        Math.max(lx, rect.width - lx),
        Math.max(ly, rect.height - ly),
      );
      const size = Math.max(48, maxRadius * 2);

      const ripple = document.createElement("span");
      ripple.className = "lg-tap-ripple";
      ripple.style.left = `${lx}px`;
      ripple.style.top = `${ly}px`;
      ripple.style.width = `${size}px`;
      ripple.style.height = `${size}px`;
      rippleLayer.appendChild(ripple);
      window.setTimeout(() => {
        ripple.remove();
      }, 560);
    },
    [],
  );

  const releasePress = useCallback(() => {
    if (!activePressRef.current) return;
    activePressRef.current.style.setProperty("--tap-scale", "1");
    activePressRef.current = null;
  }, []);

  const handleBrightnessChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const pct = Math.min(120, Math.max(80, Number(e.target.value)));
      setBrightness(pct / 100);
    },
    [],
  );

  const brightnessPct = Math.round(brightness * 100);
  const brightnessProgress = `${(((brightness - 0.8) / 0.4) * 100).toFixed(1)}%`;

  const alertCount = report.alerts.length;
  const tabItems: LiquidGlassTabItem<RadarTabId>[] = [
    { id: "radar", label: "Collapse Radar", icon: Radar, badge: alertCount },
    { id: "zipf", label: "Tail-Loss & Zipf", icon: TrendingDown },
    { id: "dupes", label: "Duplicate Storm", icon: CopyCheck },
    { id: "quarantine", label: "Quarantine Lab", icon: ShieldCheck },
  ];

  const foldConfig = isDark ? DARK_FOLD_PRESET : LIGHT_FOLD_PRESET;

  return (
    <div
      onPointerMove={handleRootPointerMove}
      onPointerLeave={clearHoverCard}
      onPointerDown={handleRootPointerDown}
      onPointerUp={releasePress}
      onPointerCancel={releasePress}
      style={{ "--cr-brightness": brightness.toFixed(2) } as React.CSSProperties}
      className="cr-root overflow-x-clip"
    >
      <div aria-hidden="true" className="cr-bg">
        <GlassFold {...foldConfig} className="h-full w-full" />
      </div>
      {/* Foreground Cockpit Container (z-index: 1 above fixed WebGL backdrop) */}
      <div className="relative z-[1]">
        {/* Floating Sticky Liquid Glass Navbar (isolated sibling backdrop, ZERO nested backdrop-filter) */}
        <div className="sticky top-4 z-40 mx-auto max-w-7xl px-6 pt-4">
        <header
          ref={navBarRef}
          onPointerMove={handleNavbarPointerMove}
          className="lg-bar flex flex-wrap items-center justify-between gap-3 px-4 py-2.5"
        >
          <div aria-hidden="true" className="lg-bar-bg" />
          <div aria-hidden="true" className="lg-optics" />

          {/* Left: Brand */}
          <div className="group relative z-10 flex items-center gap-2.5">
            <div className="cr-brand-badge flex shrink-0 items-center justify-center rounded-[10px] transition-transform duration-200 group-hover:scale-[1.03]">
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                aria-hidden="true"
                className="text-[#f8fafc]"
              >
                <circle
                  cx="12"
                  cy="12"
                  r="9"
                  opacity="0.32"
                  stroke="currentColor"
                  strokeWidth="1.5"
                />
                <path
                  d="M12 7a5 5 0 1 1-4.33 2.5"
                  opacity="0.65"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                />
                <path
                  d="M12 12l5.2-5.2"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                />
                <circle cx="12" cy="12" r="1.6" fill="currentColor" />
                <circle cx="16.2" cy="7.8" r="1.5" fill="#38bdf8" />
              </svg>
            </div>
            <span className="text-[15px] leading-none text-foreground">
              <span className="font-semibold tracking-[-0.025em]">Collapse</span>
              <span className="font-medium tracking-[-0.02em] opacity-75">
                Radar
              </span>
            </span>
          </div>

          {/* Center: Draggable Snell's-law Liquid Glass Tabs */}
          <div className="relative z-10 order-3 w-full overflow-x-auto pb-0.5 lg:order-2 lg:w-auto lg:overflow-visible lg:pb-0">
            <LiquidGlassTabs
              items={tabItems}
              value={activeTab}
              onChange={setActiveTab}
              ariaLabel="CollapseRadar Workspace Views"
              bevelDepth={10}
              scale={18}
              aberration={2.5}
              verticalGain={0.22}
            />
          </div>

          {/* Right: Live Brightness Dial + Live Engine Pill + Theme Toggle */}
          <div className="relative z-10 order-2 flex items-center gap-2 lg:order-3">
            <label
              className="hidden sm:inline-flex items-center gap-2 rounded-full border border-foreground/10 bg-foreground/[0.05] px-3 py-1.5 text-[11px] font-medium text-foreground/85"
              title={`Dashboard brightness (${brightnessPct}%)`}
            >
              <SunMedium size={15} className="text-sky-400" />
              <span>Brightness</span>
              <input
                type="range"
                min={80}
                max={120}
                step={1}
                value={brightnessPct}
                onChange={handleBrightnessChange}
                aria-label="Brightness"
                aria-valuetext={`${brightnessPct}%`}
                style={{ "--p": brightnessProgress } as React.CSSProperties}
                className="cr-brightness-slider"
              />
            </label>

            <div
              className="inline-flex items-center gap-2 rounded-full border border-foreground/10 bg-foreground/[0.05] px-3 py-1.5 text-xs font-medium"
              title={
                health
                  ? `Connected v${health.version}${health.low_memory ? " (low-memory)" : ""}`
                  : "Backend offline — viewing static demo snapshot"
              }
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  health
                    ? "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.75)]"
                    : healthOffline
                      ? "bg-amber-400"
                      : "bg-slate-400 animate-pulse"
                }`}
              />
              <span className="text-foreground/90">
                {health
                  ? `Live Engine · v${health.version}`
                  : healthOffline
                    ? "Demo Fallback"
                    : "Connecting..."}
              </span>
            </div>

            <SkyThemeToggle isDark={isDark} onToggle={toggleTheme} />
          </div>
        </header>
      </div>

        {/* Main Content */}
        <main className="mx-auto max-w-7xl space-y-6 px-6 pt-5 pb-12">
        {isOfflineFallback && loadError && (
          <GlassCard className="border-amber-500/30 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3 text-xs sm:text-sm">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
                <div>
                  <span className="font-semibold text-foreground">
                    Showing built-in offline demo data
                  </span>{" "}
                  <span className="text-muted-foreground">
                    ({loadError}). Start the FastAPI backend via{" "}
                    <code className="rounded bg-foreground/10 px-1.5 py-0.5 font-mono text-xs">
                      .\.venv\Scripts\collapseradar.exe serve
                    </code>{" "}
                    for live scans, simulation, and Parquet quarantine.
                  </span>
                </div>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={handleRetry}
                className="gap-1.5"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Reconnect
              </Button>
            </div>
          </GlassCard>
        )}

        <div className="cr-stage p-5 sm:p-6">
          {loading ? (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {Array.from({ length: 4 }).map((_, idx) => (
                  <div
                    key={`kpi-skel-${idx}`}
                    className="cr-card lg-tilt-card lg-tap-box h-28 animate-pulse rounded-2xl p-5"
                  >
                    <div className="h-3 w-24 rounded bg-foreground/10" />
                    <div className="mt-4 h-7 w-28 rounded bg-foreground/15" />
                    <div className="mt-3 h-3 w-36 rounded bg-foreground/10" />
                  </div>
                ))}
              </div>
              <div className="cr-card lg-spotlight h-80 animate-pulse rounded-2xl p-5" />
            </div>
          ) : (
            <AnimatePresence mode="wait">
              <motion.div
                key={activeTab}
                initial={reducedMotion ? false : { opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={reducedMotion ? undefined : { opacity: 0, y: -4 }}
                transition={{ duration: reducedMotion ? 0 : 0.18, ease: "easeOut" }}
              >
                {activeTab === "radar" && (
                  <RadarOverview
                    report={report}
                    selectedIndex={selectedSnapshotIndex}
                    onSelectSnapshot={setSelectedSnapshotIndex}
                    onGoToQuarantine={() => setActiveTab("quarantine")}
                  />
                )}

                {activeTab === "zipf" && (
                  <ZipfTailLab
                    report={report}
                    selectedIndex={selectedSnapshotIndex}
                    onSelectSnapshot={setSelectedSnapshotIndex}
                    simPeakRot={simPeakRot}
                    onSimPeakRotChange={setSimPeakRot}
                    simRowsPerSnapshot={simRowsPerSnapshot}
                    onSimRowsPerSnapshotChange={setSimRowsPerSnapshot}
                    simRunning={simRunning}
                    simError={simError}
                    onRunSimulation={handleRunSimulation}
                  />
                )}

                {activeTab === "dupes" && (
                  <DupeStormView
                    report={report}
                    selectedIndex={selectedSnapshotIndex}
                    onSelectSnapshot={setSelectedSnapshotIndex}
                  />
                )}

                {activeTab === "quarantine" && (
                  <QuarantineLab
                    sessionId={sessionId}
                    report={report}
                    isOfflineFallback={isOfflineFallback}
                    uploadFiles={uploadFiles}
                    onUploadFilesChange={setUploadFiles}
                    textColumn={textColumn}
                    onTextColumnChange={setTextColumn}
                    isScanning={isScanning}
                    scanError={scanError}
                    onScanErrorChange={setScanError}
                    onScanUpload={handleScanUpload}
                    dedupHamming={dedupHamming}
                    onDedupHammingChange={setDedupHamming}
                    isQuarantining={isQuarantining}
                    quarantineError={quarantineError}
                    quarantineResult={quarantineResult}
                    onRunQuarantine={handleRunQuarantine}
                  />
                )}
              </motion.div>
            </AnimatePresence>
          )}
        </div>
        </main>
      </div>
    </div>
  );
}
