import { flushSync } from "react-dom";

interface OriginPoint {
  nx: number;
  ny: number;
}

type ViewTransitionDoc = Document & {
  startViewTransition?: (callback: () => void) => {
    ready: Promise<void>;
  };
};

let lastOrigin: OriginPoint | null = null;

function pickNextOrigin(vw: number, vh: number): { ox: number; oy: number } {
  let nx = 0.08 + Math.random() * 0.84;
  let ny = 0.08 + Math.random() * 0.84;

  if (lastOrigin !== null) {
    for (let attempt = 0; attempt < 10; attempt++) {
      const candX = 0.08 + Math.random() * 0.84;
      const candY = 0.08 + Math.random() * 0.84;
      if (Math.hypot(candX - lastOrigin.nx, candY - lastOrigin.ny) >= 0.3) {
        nx = candX;
        ny = candY;
        break;
      }
      nx = candX;
      ny = candY;
    }
  }

  lastOrigin = { nx, ny };
  return { ox: nx * vw, oy: ny * vh };
}

export function buildOrganicBlobPolygon(
  ox: number,
  oy: number,
  radius: number,
  phaseA: number,
  phaseB: number,
  rotation: number,
  points = 128,
): string {
  const coords: string[] = [];
  for (let i = 0; i < points; i++) {
    const theta = (i / points) * Math.PI * 2;
    const wobble =
      1 +
      0.13 * Math.sin(3 * theta + phaseA) +
      0.06 * Math.cos(5 * theta + phaseB);
    const r = radius * wobble;
    const px = ox + Math.cos(theta + rotation) * r;
    const py = oy + Math.sin(theta + rotation) * r;
    coords.push(`${px.toFixed(1)}px ${py.toFixed(1)}px`);
  }
  return `polygon(${coords.join(", ")})`;
}

/**
 * Runs a smooth View Transitions organic liquid-blob theme reveal from a random
 * screen origin, falling back cleanly when reduced motion or API support is absent.
 */
export function runOrganicThemeTransition(applyTheme: () => void): void {
  if (typeof document === "undefined" || typeof window === "undefined") {
    applyTheme();
    return;
  }

  const doc = document as ViewTransitionDoc;
  const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;

  if (!doc.startViewTransition || reducedMotion) {
    applyTheme();
    return;
  }

  const vw = Math.max(1, window.innerWidth);
  const vh = Math.max(1, window.innerHeight);
  const { ox, oy } = pickNextOrigin(vw, vh);
  const maxRadius = Math.hypot(Math.max(ox, vw - ox), Math.max(oy, vh - oy));

  const phaseA = Math.random() * Math.PI * 2;
  const phaseB = Math.random() * Math.PI * 2;
  const startRot = Math.random() * Math.PI * 2;

  const polyStart = buildOrganicBlobPolygon(
    ox,
    oy,
    0,
    phaseA,
    phaseB,
    startRot,
  );
  const polyMid = buildOrganicBlobPolygon(
    ox,
    oy,
    maxRadius * 0.52,
    phaseA,
    phaseB,
    startRot + 0.25,
  );
  const polyEnd = buildOrganicBlobPolygon(
    ox,
    oy,
    maxRadius * 1.38,
    phaseA,
    phaseB,
    startRot + 0.45,
  );

  const transition = doc.startViewTransition(() => {
    flushSync(() => {
      applyTheme();
    });
  });

  transition.ready
    .then(() => {
      document.documentElement.animate(
        { clipPath: [polyStart, polyMid, polyEnd] },
        {
          duration: 1200,
          easing: "cubic-bezier(0.4, 0, 0.2, 1)",
          pseudoElement: "::view-transition-new(root)",
        },
      );
    })
    .catch(() => {
      // Ignore aborted transitions on rapid double-clicks
    });
}
