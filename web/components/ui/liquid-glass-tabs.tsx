"use client";

import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from "motion/react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { LiquidGlassLens } from "@/components/ui/liquid-glass";

export interface LiquidGlassTabItem<T extends string = string> {
  id: T;
  label: string;
  icon?: LucideIcon;
  badge?: string | number;
}

export interface LiquidGlassTabsProps<T extends string = string> {
  items: ReadonlyArray<LiquidGlassTabItem<T>>;
  value: T;
  onChange: (value: T) => void;
  ariaLabel?: string;
  scale?: number;
  aberration?: number;
  bevelDepth?: number;
  verticalGain?: number;
  className?: string;
}

/**
 * Draggable Snell's-law Liquid Glass tab capsule using a pixel-aligned mirror layer,
 * >8px hold-and-drag scrubbing, instant click switching, and keyboard arrow support.
 */
export function LiquidGlassTabs<T extends string = string>({
  items,
  value,
  onChange,
  ariaLabel = "Navigation tabs",
  scale = 18,
  aberration = 2.5,
  bevelDepth = 10,
  verticalGain = 0.22,
  className,
}: LiquidGlassTabsProps<T>) {
  const navRef = useRef<HTMLDivElement>(null);
  const btnRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const rectsRef = useRef<
    Record<string, { left: number; top: number; width: number; height: number }>
  >({});
  const hasInitRef = useRef(false);
  const settleTimerRef = useRef<number | null>(null);
  const suppressClickRef = useRef(false);

  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    dragging: boolean;
    grabOffset: number;
    width: number;
    minLeft: number;
    maxLeft: number;
    previewTab: T;
  } | null>(null);

  const [isDragging, setIsDragging] = useState(false);
  const [isSettling, setIsSettling] = useState(false);
  const [dragPreviewTab, setDragPreviewTab] = useState<T | null>(null);

  const reducedMotion = useReducedMotion();
  const springCfg = reducedMotion
    ? { stiffness: 2000, damping: 140, mass: 0.3 }
    : { stiffness: 380, damping: 28, mass: 0.75 };

  const xMv = useMotionValue(0);
  const wMv = useMotionValue(96);
  const topMv = useMotionValue(4);
  const hMv = useMotionValue(32);
  const opacityMv = useMotionValue(0);
  const trackWMv = useMotionValue(0);
  const trackHMv = useMotionValue(40);

  const xSpring = useSpring(xMv, springCfg);
  const wSpring = useSpring(wMv, springCfg);
  const mirrorX = useTransform(xSpring, (v) => -v);
  const mirrorY = useTransform(topMv, (v) => -v);

  const triggerSettle = useCallback(() => {
    if (reducedMotion) return;
    if (settleTimerRef.current !== null) {
      window.clearTimeout(settleTimerRef.current);
    }
    setIsSettling(true);
    settleTimerRef.current = window.setTimeout(() => {
      setIsSettling(false);
      settleTimerRef.current = null;
    }, 360);
  }, [reducedMotion]);

  const selectTab = useCallback(
    (nextTab: T) => {
      if (nextTab !== value) {
        triggerSettle();
        onChange(nextTab);
      }
    },
    [onChange, triggerSettle, value],
  );

  useEffect(() => {
    return () => {
      if (settleTimerRef.current !== null) {
        window.clearTimeout(settleTimerRef.current);
      }
    };
  }, []);

  const measureAll = useCallback(() => {
    const next: Record<
      string,
      { left: number; top: number; width: number; height: number }
    > = {};
    for (const item of items) {
      const btn = btnRefs.current[item.id];
      if (!btn) continue;
      next[item.id] = {
        left: btn.offsetLeft,
        top: btn.offsetTop,
        width: btn.offsetWidth,
        height: btn.offsetHeight,
      };
    }
    rectsRef.current = next;
    return next;
  }, [items]);

  useLayoutEffect(() => {
    const rects = measureAll();
    const activeRect = rects[value];
    if (!activeRect) return;

    const nav = navRef.current;
    if (nav) {
      trackWMv.jump(nav.clientWidth);
      trackHMv.jump(nav.clientHeight);
    }

    topMv.jump(activeRect.top);
    hMv.jump(activeRect.height);
    opacityMv.jump(1);

    if (!hasInitRef.current) {
      xMv.jump(activeRect.left);
      wMv.jump(activeRect.width);
      xSpring.jump(activeRect.left);
      wSpring.jump(activeRect.width);
      hasInitRef.current = true;
    } else if (!isDragging) {
      xMv.set(activeRect.left);
      wMv.set(activeRect.width);
    }

    const syncGeometry = () => {
      const updated = measureAll();
      const curr = updated[value];
      if (!curr) return;
      if (navRef.current) {
        trackWMv.jump(navRef.current.clientWidth);
        trackHMv.jump(navRef.current.clientHeight);
      }
      topMv.jump(curr.top);
      hMv.jump(curr.height);
      xMv.jump(curr.left);
      wMv.jump(curr.width);
    };

    let ro: ResizeObserver | null = null;
    if (nav && typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(syncGeometry);
      ro.observe(nav);
    }
    window.addEventListener("resize", syncGeometry);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", syncGeometry);
    };
  }, [
    value,
    isDragging,
    measureAll,
    xMv,
    wMv,
    topMv,
    hMv,
    opacityMv,
    trackWMv,
    trackHMv,
    xSpring,
    wSpring,
  ]);

  const findNearestTab = useCallback(
    (centerX: number): T => {
      const rects = rectsRef.current;
      let bestId = items[0].id;
      let bestDist = Number.POSITIVE_INFINITY;
      for (const item of items) {
        const r = rects[item.id];
        if (!r) continue;
        const dist = Math.abs(r.left + r.width / 2 - centerX);
        if (dist < bestDist) {
          bestDist = dist;
          bestId = item.id;
        }
      }
      return bestId;
    },
    [items],
  );

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    const nav = navRef.current;
    if (!nav || items.length === 0) return;

    const rects = measureAll();
    const firstRect = rects[items[0].id];
    const lastRect = rects[items[items.length - 1].id];
    if (!firstRect || !lastRect) return;

    const navRect = nav.getBoundingClientRect();
    const originLeft = xSpring.get();
    const width = wSpring.get();
    const localX = e.clientX - navRect.left;
    const insideDroplet = localX >= originLeft && localX <= originLeft + width;
    const grabOffset = insideDroplet ? localX - originLeft : width / 2;

    dragRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      dragging: false,
      grabOffset,
      width,
      minLeft: firstRect.left,
      maxLeft: Math.max(firstRect.left, lastRect.left + lastRect.width - width),
      previewTab: value,
    };
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    const nav = navRef.current;
    if (!drag || !nav) return;

    if (!drag.dragging) {
      if (Math.abs(e.clientX - drag.startX) <= 8) return;
      drag.dragging = true;
      setIsDragging(true);
      try {
        nav.setPointerCapture(drag.pointerId);
      } catch {
        // Ignore capture failures for synthetic events
      }
    }

    const navRect = nav.getBoundingClientRect();
    const localX = e.clientX - navRect.left;
    const rawLeft = localX - drag.grabOffset;
    const clampedLeft = Math.max(drag.minLeft, Math.min(drag.maxLeft, rawLeft));
    const dropletCenter = clampedLeft + drag.width / 2;
    const nearest = findNearestTab(dropletCenter);
    const nearestRect = rectsRef.current[nearest];

    drag.previewTab = nearest;
    setDragPreviewTab(nearest);
    xMv.set(clampedLeft);
    if (nearestRect) {
      wMv.set(nearestRect.width);
      drag.width = nearestRect.width;
      const lastRect = rectsRef.current[items[items.length - 1].id];
      if (lastRect) {
        drag.maxLeft = Math.max(
          drag.minLeft,
          lastRect.left + lastRect.width - nearestRect.width,
        );
      }
    }
  };

  const finishDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag || !drag.dragging) return;

    try {
      if (e.currentTarget.hasPointerCapture(drag.pointerId)) {
        e.currentTarget.releasePointerCapture(drag.pointerId);
      }
    } catch {
      // Ignore release errors
    }

    suppressClickRef.current = true;
    window.setTimeout(() => {
      suppressClickRef.current = false;
    }, 60);

    setIsDragging(false);
    setDragPreviewTab(null);
    const targetTab = drag.previewTab;
    const targetRect = rectsRef.current[targetTab];
    if (targetRect) {
      xMv.set(targetRect.left);
      wMv.set(targetRect.width);
    }
    if (targetTab !== value) {
      selectTab(targetTab);
    }
  };

  const highlightedId = dragPreviewTab ?? value;
  const dropletScale = reducedMotion
    ? 1
    : isDragging
      ? 1.07
      : isSettling
        ? 1.04
        : 1;

  return (
    <div
      ref={navRef}
      role="tablist"
      aria-label={ariaLabel}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={finishDrag}
      onPointerCancel={finishDrag}
      className={cn(
        "lg-track relative inline-flex items-center gap-1 rounded-full p-1 select-none",
        className,
      )}
    >
      {/* Layer 1: Real Interactive Tab Buttons */}
      {items.map((item, idx) => {
        const Icon = item.icon;
        const isActive = item.id === value;
        const isLit = item.id === highlightedId;
        const hasBadge =
          item.badge !== undefined && item.badge !== "" && item.badge !== 0;

        return (
          <button
            key={item.id}
            ref={(node) => {
              btnRefs.current[item.id] = node;
            }}
            role="tab"
            aria-selected={isActive}
            aria-current={isActive ? "page" : undefined}
            type="button"
            onClick={() => {
              if (suppressClickRef.current) return;
              selectTab(item.id);
            }}
            onKeyDown={(e) => {
              let nextIdx = -1;
              if (e.key === "ArrowRight") nextIdx = (idx + 1) % items.length;
              else if (e.key === "ArrowLeft")
                nextIdx = (idx - 1 + items.length) % items.length;
              else if (e.key === "Home") nextIdx = 0;
              else if (e.key === "End") nextIdx = items.length - 1;
              if (nextIdx >= 0) {
                e.preventDefault();
                const nextTab = items[nextIdx].id;
                selectTab(nextTab);
                btnRefs.current[nextTab]?.focus();
              }
            }}
            className="lg-tab-btn relative z-[1] rounded-full px-3.5 py-1.5 text-xs sm:text-sm font-semibold whitespace-nowrap cursor-pointer inline-flex items-center gap-1.5 transition-colors duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-current"
            style={{
              color: isLit ? "var(--lg-tab-active)" : "var(--lg-tab-inactive)",
              opacity: isLit ? 1 : 0.78,
            }}
          >
            {Icon && <Icon className="h-3.5 w-3.5 shrink-0" />}
            <span>{item.label}</span>
            {hasBadge && (
              <span
                className="lg-badge rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none"
                style={{
                  color: isLit
                    ? "var(--lg-tab-active)"
                    : "var(--lg-tab-inactive)",
                }}
              >
                {item.badge}
              </span>
            )}
          </button>
        );
      })}

      {/* Layer 2: Floating Refractive Droplet + Pixel-Aligned Counter-Shifted Mirror Row */}
      <motion.div
        aria-hidden="true"
        className="pointer-events-none absolute top-0 left-0 z-10"
        style={{
          x: xSpring,
          y: topMv,
          width: wSpring,
          height: hMv,
          opacity: opacityMv,
          transformOrigin: "center",
          willChange: "transform",
        }}
      >
        <motion.div
          className="h-full w-full rounded-full"
          animate={{ scale: dropletScale }}
          transition={{ type: "spring", stiffness: 420, damping: 28 }}
        >
          <LiquidGlassLens
            radius={999}
            bevelDepth={bevelDepth}
            scale={scale}
            aberration={aberration}
            verticalGain={verticalGain}
            frost={0}
            overlay={
              <div className="lg-rim pointer-events-none absolute inset-0 z-[2] rounded-full" />
            }
          >
            <div
              className="relative h-full w-full"
              style={{ backgroundColor: "var(--lg-lens-bg)" }}
            >
              <motion.div
                aria-hidden="true"
                className="pointer-events-none absolute top-0 left-0 inline-flex items-center gap-1 p-1 whitespace-nowrap"
                style={{
                  x: mirrorX,
                  y: mirrorY,
                  width: trackWMv,
                  height: trackHMv,
                }}
              >
                {items.map((item) => {
                  const Icon = item.icon;
                  const hasBadge =
                    item.badge !== undefined &&
                    item.badge !== "" &&
                    item.badge !== 0;
                  return (
                    <div
                      key={`mirror-${item.id}`}
                      className="rounded-full px-3.5 py-1.5 text-xs sm:text-sm font-semibold whitespace-nowrap inline-flex items-center gap-1.5"
                      style={{ color: "var(--lg-lens-ink)" }}
                    >
                      {Icon && <Icon className="h-3.5 w-3.5 shrink-0" />}
                      <span>{item.label}</span>
                      {hasBadge && (
                        <span
                          className="lg-badge rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none"
                          style={{ color: "var(--lg-lens-ink)" }}
                        >
                          {item.badge}
                        </span>
                      )}
                    </div>
                  );
                })}
              </motion.div>
            </div>
          </LiquidGlassLens>
        </motion.div>
      </motion.div>
    </div>
  );
}
