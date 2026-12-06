"use client";

import React, { useEffect, useLayoutEffect, useRef } from "react";

export interface GlassFoldProps {
  color1?: string;
  color2?: string;
  color3?: string;
  speed?: number;
  scale?: number;
  noise?: number;
  angle?: number;
  lightMode?: boolean;
  className?: string;
}

const VERT_SRC = `
attribute vec2 a_pos;
varying vec2 v_uv;
void main() {
  v_uv = a_pos * 0.5 + 0.5;
  gl_Position = vec4(a_pos, 0.0, 1.0);
}
`;

const FRAG_SRC = `
precision highp float;

varying vec2 v_uv;

uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_color1;
uniform vec3 u_color2;
uniform vec3 u_color3;
uniform float u_scale;
uniform float u_noise;
uniform float u_angle;
uniform float u_lightMode;

mat2 rot(float a) {
  float c = cos(a);
  float s = sin(a);
  return mat2(c, -s, s, c);
}

vec2 centered(vec2 uv) {
  float aspect = u_resolution.x / max(u_resolution.y, 1.0);
  return (uv - 0.5) * vec2(aspect, 1.0);
}

float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

vec3 shade(vec2 uv, float time) {
  vec2 cUv = centered(uv);
  vec2 q = rot(u_angle) * cUv * 2.0 * u_scale;

  vec3 color;
  if (u_lightMode < 0.5) {
    color = mix(
      u_color2,
      u_color2 * 0.45,
      clamp(length(cUv) * 1.3, 0.0, 1.0)
    );
  } else {
    color = mix(
      u_color2,
      mix(u_color2, u_color1, 0.18),
      clamp(length(cUv) * 1.2, 0.0, 1.0)
    );
  }

  for (int i = 0; i < 6; i++) {
    float fi = float(i);
    float phase = fi * 1.08;
    float t = time * (0.28 + fi * 0.045) + phase;
    float wave = sin(q.y * (1.2 + fi * 0.16) + t) * 0.42
      + cos(q.y * 0.68 - t * 0.72) * 0.22;
    float offset = (fi - 2.5) * 0.36;
    float s = q.x - offset + wave;
    float crease = abs(s);

    float pane = smoothstep(-0.65, 0.65, s);
    float back = smoothstep(0.95, 0.0, crease);
    float body = smoothstep(0.62, 0.0, crease) * 0.58 + back * 0.25;
    float fresnel = pow(clamp(1.0 - crease * 1.15, 0.0, 1.0), 2.2);
    float rim = exp(-crease * 16.0);
    float inner = exp(-crease * 5.2);
    float bloom = exp(-crease * 2.1);

    if (u_lightMode < 0.5) {
      vec3 tint = mix(u_color1, u_color3, fresnel * 0.55);
      vec3 light = tint * (pane * (body * 0.68 + fresnel * 0.42))
        + u_color3 * (pane * (rim * 1.05 + inner * 0.34) + bloom * 0.24);
      color += light * (1.0 - color);
    } else {
      color = mix(
        color,
        u_color1,
        clamp(pane * (body * 0.34 + fresnel * 0.28), 0.0, 0.65)
      );
      vec3 edgeGlow = u_color3 * (pane * (rim * 0.92 + inner * 0.26) + bloom * 0.18);
      color += edgeGlow * (1.0 - color);
    }
  }

  float grain = (hash21(gl_FragCoord.xy + fract(time) * 31.0) - 0.5) * u_noise;
  return clamp(color + grain, 0.0, 1.0);
}

void main() {
  gl_FragColor = vec4(shade(v_uv, u_time), 1.0);
}
`;

function parseHexColor(hex: string): [number, number, number] {
  const cleaned = hex.trim().replace(/^#/, "");
  if (cleaned.length === 3) {
    const r = parseInt(cleaned[0] + cleaned[0], 16) / 255;
    const g = parseInt(cleaned[1] + cleaned[1], 16) / 255;
    const b = parseInt(cleaned[2] + cleaned[2], 16) / 255;
    return [r || 0, g || 0, b || 0];
  }
  if (cleaned.length >= 6) {
    const r = parseInt(cleaned.slice(0, 2), 16) / 255;
    const g = parseInt(cleaned.slice(2, 4), 16) / 255;
    const b = parseInt(cleaned.slice(4, 6), 16) / 255;
    return [
      Number.isFinite(r) ? r : 0,
      Number.isFinite(g) ? g : 0,
      Number.isFinite(b) ? b : 0,
    ];
  }
  return [0.12, 0.24, 0.78];
}

function compileShader(
  gl: WebGLRenderingContext,
  type: number,
  source: string,
): WebGLShader | null {
  const shader = gl.createShader(type);
  if (!shader) {
    console.error("GlassFold: unable to allocate WebGL shader.");
    return null;
  }
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(shader) ?? "Unknown shader error";
    console.error("GlassFold shader compile failed:", log);
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}

/**
 * Zero-dependency WebGL animated folded glass ribbons canvas.
 * Supports luminous Dark Mode folds and crisp tinted Light Mode crystalline panes.
 */
export function GlassFold({
  color1 = "#1e3cc8",
  color2 = "#06081e",
  color3 = "#96d7ff",
  speed = 0.5,
  scale = 1,
  noise = 0.12,
  angle = 0.6,
  lightMode = false,
  className,
}: GlassFoldProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drawNowRef = useRef<(() => void) | null>(null);
  const propsRef = useRef({
    color1,
    color2,
    color3,
    speed,
    scale,
    noise,
    angle,
    lightMode,
  });

  useLayoutEffect(() => {
    propsRef.current = {
      color1,
      color2,
      color3,
      speed,
      scale,
      noise,
      angle,
      lightMode,
    };
    drawNowRef.current?.();
  }, [color1, color2, color3, speed, scale, noise, angle, lightMode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const gl = canvas.getContext("webgl", {
      antialias: false,
      alpha: false,
      preserveDrawingBuffer: true,
    });
    if (!gl) return;

    const vertShader = compileShader(gl, gl.VERTEX_SHADER, VERT_SRC);
    const fragShader = compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC);
    if (!vertShader || !fragShader) {
      if (vertShader) gl.deleteShader(vertShader);
      if (fragShader) gl.deleteShader(fragShader);
      return;
    }

    const program = gl.createProgram();
    if (!program) {
      console.error("GlassFold: unable to create WebGL program.");
      gl.deleteShader(vertShader);
      gl.deleteShader(fragShader);
      return;
    }
    gl.attachShader(program, vertShader);
    gl.attachShader(program, fragShader);
    gl.linkProgram(program);

    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      const log = gl.getProgramInfoLog(program) ?? "Unknown link error";
      console.error("GlassFold program link failed:", log);
      gl.deleteProgram(program);
      gl.deleteShader(vertShader);
      gl.deleteShader(fragShader);
      return;
    }

    const quadBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quadBuffer);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW,
    );

    const aPosLoc = gl.getAttribLocation(program, "a_pos");
    const uResLoc = gl.getUniformLocation(program, "u_resolution");
    const uTimeLoc = gl.getUniformLocation(program, "u_time");
    const uColor1Loc = gl.getUniformLocation(program, "u_color1");
    const uColor2Loc = gl.getUniformLocation(program, "u_color2");
    const uColor3Loc = gl.getUniformLocation(program, "u_color3");
    const uScaleLoc = gl.getUniformLocation(program, "u_scale");
    const uNoiseLoc = gl.getUniformLocation(program, "u_noise");
    const uAngleLoc = gl.getUniformLocation(program, "u_angle");
    const uLightModeLoc = gl.getUniformLocation(program, "u_lightMode");

    gl.useProgram(program);
    gl.enableVertexAttribArray(aPosLoc);
    gl.vertexAttribPointer(aPosLoc, 2, gl.FLOAT, false, 0, 0);

    let simTime = 0;
    let lastTimestamp = performance.now();
    let rafId: number | null = null;
    let disposed = false;

    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

    const syncCanvasSize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
      const rect = canvas.getBoundingClientRect();
      const targetW = Math.max(1, Math.round(rect.width * dpr));
      const targetH = Math.max(1, Math.round(rect.height * dpr));
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }
      gl.viewport(0, 0, canvas.width, canvas.height);
    };

    const renderFrame = () => {
      if (disposed) return;
      syncCanvasSize();
      const p = propsRef.current;
      const c1 = parseHexColor(p.color1);
      const c2 = parseHexColor(p.color2);
      const c3 = parseHexColor(p.color3);

      gl.useProgram(program);
      gl.uniform2f(uResLoc, canvas.width, canvas.height);
      gl.uniform1f(uTimeLoc, simTime);
      gl.uniform3f(uColor1Loc, c1[0], c1[1], c1[2]);
      gl.uniform3f(uColor2Loc, c2[0], c2[1], c2[2]);
      gl.uniform3f(uColor3Loc, c3[0], c3[1], c3[2]);
      gl.uniform1f(uScaleLoc, p.scale);
      gl.uniform1f(uNoiseLoc, p.noise);
      gl.uniform1f(uAngleLoc, p.angle);
      gl.uniform1f(uLightModeLoc, p.lightMode ? 1.0 : 0.0);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };

    drawNowRef.current = renderFrame;

    const stopLoop = () => {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
    };

    const tick = (now: number) => {
      if (disposed || document.hidden || motionQuery.matches) {
        rafId = null;
        return;
      }
      const dt = Math.min(0.1, Math.max(0, (now - lastTimestamp) / 1000));
      lastTimestamp = now;
      simTime += dt * propsRef.current.speed;
      renderFrame();
      rafId = window.requestAnimationFrame(tick);
    };

    const startLoop = () => {
      if (disposed || document.hidden) return;
      renderFrame();
      if (motionQuery.matches) {
        stopLoop();
        return;
      }
      if (rafId === null) {
        lastTimestamp = performance.now();
        rafId = window.requestAnimationFrame(tick);
      }
    };

    const handleVisibility = () => {
      if (document.hidden) {
        stopLoop();
      } else {
        startLoop();
      }
    };

    const handleMotionChange = () => {
      if (motionQuery.matches) {
        stopLoop();
        renderFrame();
      } else {
        startLoop();
      }
    };

    let resizeObserver: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      resizeObserver = new ResizeObserver(() => {
        renderFrame();
      });
      resizeObserver.observe(canvas);
    }

    document.addEventListener("visibilitychange", handleVisibility);
    motionQuery.addEventListener("change", handleMotionChange);
    startLoop();

    return () => {
      disposed = true;
      drawNowRef.current = null;
      stopLoop();
      resizeObserver?.disconnect();
      document.removeEventListener("visibilitychange", handleVisibility);
      motionQuery.removeEventListener("change", handleMotionChange);
      if (quadBuffer) gl.deleteBuffer(quadBuffer);
      gl.deleteProgram(program);
      gl.deleteShader(vertShader);
      gl.deleteShader(fragShader);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      className={className}
      style={{
        position: "absolute",
        inset: 0,
        display: "block",
        width: "100%",
        height: "100%",
      }}
    />
  );
}
