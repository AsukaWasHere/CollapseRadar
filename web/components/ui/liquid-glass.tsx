"use client";

import React, { useEffect, useId, useState } from "react";
import { useReducedMotion } from "motion/react";
import { cn } from "@/lib/utils";

export interface DisplacementOptions {
  verticalGain?: number;
  dpr?: number;
}

/**
 * Signed Distance Function for a centered rounded box of half-extents (hw, hh)
 * and corner radius r. Negative inside, zero on rim, positive outside.
 */
export function sdRoundedBox(
  px: number,
  py: number,
  hw: number,
  hh: number,
  r: number,
): number {
  const cr = Math.max(0, Math.min(r, hw, hh));
  const qx = Math.abs(px) - (hw - cr);
  const qy = Math.abs(py) - (hh - cr);
  return (
    Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) +
    Math.min(Math.max(qx, qy), 0) -
    cr
  );
}

/** Smooth squircle-dome slope refraction via Snell's law (air n1=1 -> crown glass n2=1.52). */
export function buildPhiTable(
  bezelDepth: number,
  samples = 256,
  ior = 1.52,
): Float32Array {
  const table = new Float32Array(samples);
  const eps = 1e-4;
  const heightAt = (u: number): number => {
    const clamped = Math.max(0, Math.min(1, u));
    return Math.pow(Math.max(0, 1 - Math.pow(clamped, 4)), 0.25);
  };

  let maxPhi = 1e-5;
  for (let i = 0; i < samples; i++) {
    const t = i / (samples - 1);
    const u0 = Math.max(0, t - eps);
    const u1 = Math.min(1, t + eps);
    const slope = Math.abs(
      (heightAt(u0) - heightAt(u1)) / Math.max(eps, u1 - u0),
    );
    const alpha = Math.atan(slope * (bezelDepth > 0 ? 1 : 0));
    const beta = Math.asin(Math.min(0.999, Math.sin(alpha) / ior));
    const phi = Math.max(0, alpha - beta);
    table[i] = phi;
    if (phi > maxPhi) maxPhi = phi;
  }

  for (let i = 0; i < samples; i++) {
    table[i] = table[i] / maxPhi;
  }
  return table;
}

export function bendFromDepth(
  depth: number,
  bevelDepth: number,
  phiTable: Float32Array,
): number {
  if (bevelDepth <= 0 || depth >= bevelDepth || depth < 0) return 0;
  const t = 1 - depth / bevelDepth;
  const fIdx = Math.max(0, Math.min(1, t)) * (phiTable.length - 1);
  const lo = Math.floor(fIdx);
  const hi = Math.min(phiTable.length - 1, lo + 1);
  const frac = fIdx - lo;
  return phiTable[lo] * (1 - frac) + phiTable[hi] * frac;
}

function clampByte(n: number): number {
  return n < 0 ? 0 : n > 255 ? 255 : n;
}

/**
 * Generates an RG optical displacement buffer for the squircle-dome bevel
 * with verticalGain attenuation and a 1.5px outer edge taper so flat interiors stay crisp.
 */
export function computeDisplacementData(
  width: number,
  height: number,
  radius: number,
  bevelDepth: number,
  options: DisplacementOptions = {},
): ImageData {
  const { verticalGain = 1.0, dpr = 2 } = options;
  const w = Math.max(1, Math.round(width));
  const h = Math.max(1, Math.round(height));
  const data = new Uint8ClampedArray(w * h * 4);

  const hw = w / 2;
  const hh = h / 2;
  const cr = Math.max(0, Math.min(radius, hw, hh));
  const bevel = Math.max(
    2,
    Math.min(bevelDepth, cr > 0 ? cr : Math.min(hw, hh)),
  );
  const phiTable = buildPhiTable(bevel);
  const fadePx = Math.max(1, 1.5 * dpr);

  for (let y = 0; y < h; y++) {
    const py = y + 0.5 - hh;
    const qy = Math.abs(py) - (hh - cr);
    const outY = qy > 0 ? qy : 0;

    for (let x = 0; x < w; x++) {
      const idx = (y * w + x) * 4;
      const px = x + 0.5 - hw;
      const qx = Math.abs(px) - (hw - cr);
      const outX = qx > 0 ? qx : 0;

      const outLen = Math.hypot(outX, outY);
      const d = sdRoundedBox(px, py, hw, hh, cr);

      if (d >= 0 || -d >= bevel) {
        data[idx] = 128;
        data[idx + 1] = 128;
        data[idx + 2] = 128;
        data[idx + 3] = 255;
        continue;
      }

      let nx = 0;
      let ny = 0;
      if (outLen > 1e-4) {
        nx = (px >= 0 ? 1 : -1) * (outX / outLen);
        ny = (py >= 0 ? 1 : -1) * (outY / outLen);
      } else if (qx > qy) {
        nx = px >= 0 ? 1 : -1;
      } else {
        ny = py >= 0 ? 1 : -1;
      }

      const edgeFade = Math.min(1, -d / fadePx);
      const bend = bendFromDepth(-d, bevel, phiTable) * edgeFade;
      const dx = Math.max(-1, Math.min(1, -nx * bend));
      const dy = Math.max(-1, Math.min(1, -ny * bend * verticalGain));
      data[idx] = clampByte(Math.round(128 + dx * 127));
      data[idx + 1] = clampByte(Math.round(128 + dy * 127));
      data[idx + 2] = 128;
      data[idx + 3] = 255;
    }
  }

  return new ImageData(data, w, h);
}

export function generateDisplacementBlobUrl(
  width: number,
  height: number,
  radius: number,
  bevelDepth: number,
  options: DisplacementOptions = {},
): Promise<string> {
  return new Promise((resolve) => {
    const w = Math.max(1, Math.min(1024, Math.round(width)));
    const h = Math.max(1, Math.min(512, Math.round(height)));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      resolve("");
      return;
    }
    ctx.putImageData(
      computeDisplacementData(w, h, radius, bevelDepth, options),
      0,
      0,
    );
    canvas.toBlob((blob) => {
      resolve(blob ? URL.createObjectURL(blob) : "");
    }, "image/png");
  });
}

const MAX_LENS_CACHE = 24;
const lensBlobCache = new Map<string, string>();

function getCachedLensUrl(key: string): string | undefined {
  const hit = lensBlobCache.get(key);
  if (!hit) return undefined;
  lensBlobCache.delete(key);
  lensBlobCache.set(key, hit);
  return hit;
}

function setCachedLensUrl(key: string, url: string): void {
  if (lensBlobCache.has(key)) {
    lensBlobCache.delete(key);
  } else if (lensBlobCache.size >= MAX_LENS_CACHE) {
    const oldestKey = lensBlobCache.keys().next().value;
    if (oldestKey !== undefined) {
      const oldestUrl = lensBlobCache.get(oldestKey);
      lensBlobCache.delete(oldestKey);
      if (oldestUrl) URL.revokeObjectURL(oldestUrl);
    }
  }
  lensBlobCache.set(key, url);
}

function prefersReducedTransparency(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia("(prefers-reduced-transparency: reduce)").matches;
}

export interface LiquidGlassLensProps
  extends React.HTMLAttributes<HTMLDivElement> {
  radius?: number;
  bevelDepth?: number;
  scale?: number;
  aberration?: number;
  frost?: number;
  verticalGain?: number;
  overlay?: React.ReactNode;
  children?: React.ReactNode;
}

/**
 * Pixel-aligned Mirror Refraction Lens using standard CSS `filter: url(#...)`
 * with `filterUnits="objectBoundingBox"` and `contain: paint`.
 * Zero `backdrop-filter: url(...)` offset bugs and zero nested backdrop filters.
 */
export function LiquidGlassLens({
  radius = 999,
  bevelDepth = 10,
  scale = 18,
  aberration = 2.5,
  frost = 0,
  verticalGain = 0.22,
  overlay,
  className,
  style,
  children,
  ...rest
}: LiquidGlassLensProps) {
  const uid = useId().replace(/:/g, "");
  const filterId = `lg-mirror-${uid}`;
  const reducedMotion = useReducedMotion();
  const [mapUrl, setMapUrl] = useState<string>("");

  const mapW = 256;
  const mapH = 88;
  const mapRadius = radius >= 999 ? mapH / 2 : Math.min(radius, mapH / 2);
  const scaledBevel = bevelDepth * (mapH / 40);
  const cacheKey = `${mapW}x${mapH}-${mapRadius}-${scaledBevel.toFixed(1)}-vg${verticalGain.toFixed(2)}`;
  const cachedMapUrl = getCachedLensUrl(cacheKey) ?? "";

  useEffect(() => {
    if (reducedMotion || prefersReducedTransparency()) {
      return;
    }
    if (lensBlobCache.has(cacheKey)) return;

    let cancelled = false;
    void generateDisplacementBlobUrl(mapW, mapH, mapRadius, scaledBevel, {
      verticalGain,
      dpr: 2,
    }).then((url) => {
      if (cancelled || !url) return;
      setCachedLensUrl(cacheKey, url);
      setMapUrl(url);
    });

    return () => {
      cancelled = true;
    };
  }, [cacheKey, mapRadius, scaledBevel, verticalGain, reducedMotion]);

  const resolvedMapUrl =
    reducedMotion || prefersReducedTransparency() ? "" : cachedMapUrl || mapUrl;
  const activeFilter = resolvedMapUrl ? `url(#${filterId})` : undefined;
  const sourceIn = frost > 0 ? "blurred" : "SourceGraphic";

  return (
    <div
      className={cn("relative h-full w-full", className)}
      style={{
        borderRadius: radius >= 999 ? 9999 : radius,
        backgroundColor: "var(--lg-lens-bg, #171c24)",
        ...style,
      }}
      {...rest}
    >
      {resolvedMapUrl && (
        <svg
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 h-full w-full opacity-0"
        >
          <defs>
            <filter
              id={filterId}
              filterUnits="objectBoundingBox"
              x="0%"
              y="0%"
              width="100%"
              height="100%"
              colorInterpolationFilters="sRGB"
            >
              <feImage
                href={resolvedMapUrl}
                x="0%"
                y="0%"
                width="100%"
                height="100%"
                preserveAspectRatio="none"
                result="map"
              />

              {frost > 0 && (
                <feGaussianBlur
                  in="SourceGraphic"
                  stdDeviation={frost}
                  result="blurred"
                />
              )}

              <feDisplacementMap
                in={sourceIn}
                in2="map"
                scale={scale + aberration}
                xChannelSelector="R"
                yChannelSelector="G"
                result="dispR"
              />
              <feDisplacementMap
                in={sourceIn}
                in2="map"
                scale={scale}
                xChannelSelector="R"
                yChannelSelector="G"
                result="dispG"
              />
              <feDisplacementMap
                in={sourceIn}
                in2="map"
                scale={Math.max(0, scale - aberration)}
                xChannelSelector="R"
                yChannelSelector="G"
                result="dispB"
              />

              <feColorMatrix
                in="dispR"
                type="matrix"
                values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0"
                result="rOnly"
              />
              <feColorMatrix
                in="dispG"
                type="matrix"
                values="0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0"
                result="gOnly"
              />
              <feColorMatrix
                in="dispB"
                type="matrix"
                values="0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0"
                result="bOnly"
              />

              <feBlend in="rOnly" in2="gOnly" mode="screen" result="rg" />
              <feBlend in="rg" in2="bOnly" mode="screen" result="rgb" />
              <feComposite in="rgb" in2="dispG" operator="atop" />
            </filter>
          </defs>
        </svg>
      )}

      <div
        className="relative h-full w-full overflow-hidden"
        style={{
          borderRadius: radius >= 999 ? 9999 : radius,
          contain: "paint",
          filter: activeFilter,
        }}
      >
        {children}
      </div>

      {overlay}
    </div>
  );
}
