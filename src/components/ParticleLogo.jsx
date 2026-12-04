import { useEffect, useRef } from "react";
import { SHIELD_PATH } from "./Logo";
import { cssVar } from "@/lib/theme";

/**
 * The GANShield mark and wordmark, drawn as square "packet" particles.
 *
 * Cycle: particles stream in and assemble the logo, hold, then a sweep runs
 * left to right and the logo disintegrates into drifting packets, and the
 * loop repeats. The pointer pushes particles away; a click disintegrates
 * the logo immediately. With reduced motion the logo is drawn once, still.
 */

const HOLD_MS = 4200;
const SWEEP_MS = 1300;
const DRIFT_MS = 1500;

const INK = 1;
const SIGNAL = 2;

function layout(width) {
  const stacked = width < 620;
  const height = stacked ? Math.round(width * 0.66) : Math.round(Math.min(300, Math.max(170, width * 0.24)));
  return { width, height, stacked };
}

/** Draw the logo offscreen in two flag colours and sample it into points. */
function samplePoints({ width, height, stacked }) {
  const c = document.createElement("canvas");
  c.width = width;
  c.height = height;
  const ctx = c.getContext("2d", { willReadFrequently: true });

  const markH = stacked ? height * 0.6 : height * 0.86;
  const s = markH / 40;
  const markW = 48 * s;

  ctx.font = `800 100px Archivo, sans-serif`;
  if ("fontStretch" in ctx) ctx.fontStretch = "expanded";
  const word = "GANShield";
  const base = ctx.measureText(word).width;

  let fontSize;
  let markX;
  let markY;
  let textX;
  let textY;
  if (stacked) {
    fontSize = Math.min((width * 0.92 * 100) / base, height * 0.3);
    markX = (width - markW) / 2 + markW * 0.08;
    markY = 0;
    ctx.font = `800 ${fontSize}px Archivo, sans-serif`;
    if ("fontStretch" in ctx) ctx.fontStretch = "expanded";
    textX = (width - ctx.measureText(word).width) / 2;
    textY = height - fontSize * 0.18;
  } else {
    const gap = markW * 0.16;
    fontSize = Math.min(((width - markW - gap) * 0.98 * 100) / base, height * 0.62);
    ctx.font = `800 ${fontSize}px Archivo, sans-serif`;
    if ("fontStretch" in ctx) ctx.fontStretch = "expanded";
    const textW = ctx.measureText(word).width;
    const total = markW + gap + textW;
    markX = (width - total) / 2;
    markY = (height - markH) / 2;
    textX = markX + markW + gap;
    textY = height / 2 + fontSize * 0.36;
  }

  // Shield (ink) with the scan slot cut out.
  ctx.save();
  ctx.translate(markX, markY);
  ctx.scale(s, s);
  ctx.fillStyle = "#000";
  ctx.fill(new Path2D(SHIELD_PATH));
  ctx.clearRect(0, 17, 48, 4.2);
  // Packets leaving through the slot (signal).
  ctx.fillStyle = "#f00";
  [22, 29, 36.5, 43.5].forEach((x) => ctx.fillRect(x, 17.6, 3, 3));
  ctx.restore();

  ctx.fillStyle = "#000";
  ctx.fillText(word, textX, textY);

  const step = width > 1000 ? 4 : 3;
  const data = ctx.getImageData(0, 0, width, height).data;
  const points = [];
  for (let y = 0; y < height; y += step) {
    for (let x = 0; x < width; x += step) {
      const i = (y * width + x) * 4;
      if (data[i + 3] > 140) {
        points.push({ x, y, kind: data[i] > 160 ? SIGNAL : INK });
      }
    }
  }
  return { points, step };
}

export default function ParticleLogo({ className = "" }) {
  const wrapRef = useRef(null);
  const canvasRef = useRef(null);

  useEffect(() => {
    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let particles = [];
    let dims = layout(wrap.clientWidth || 800);
    let size = 2;
    let colors = { ink: "#ece9e2", signal: "#e2b33d" };
    let phase = "assemble";
    let phaseStart = performance.now();
    let raf = 0;
    let visible = true;
    const pointer = { x: -9999, y: -9999, active: false };

    const readColors = () => {
      colors = { ink: cssVar("--ink") || colors.ink, signal: cssVar("--signal") || colors.signal };
    };

    const build = () => {
      dims = layout(wrap.clientWidth || 800);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = dims.width * dpr;
      canvas.height = dims.height * dpr;
      canvas.style.height = `${dims.height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const { points, step } = samplePoints(dims);
      size = Math.max(1.5, step - 1);
      particles = points.map((p) => ({
        hx: p.x,
        hy: p.y,
        kind: p.kind,
        x: p.x,
        y: p.y,
        vx: 0,
        vy: 0,
        a: reduced ? 1 : 0,
        delay: 0,
        drifting: false,
      }));
      if (!reduced) startAssemble(performance.now());
      draw();
    };

    const startAssemble = (now) => {
      phase = "assemble";
      phaseStart = now;
      for (const p of particles) {
        // Packets arrive from the left edge, roughly on their own row.
        p.x = -20 - Math.random() * dims.width * 0.35;
        p.y = p.hy + (Math.random() - 0.5) * dims.height * 0.6;
        p.vx = 0;
        p.vy = 0;
        p.a = 0;
        p.drifting = false;
        p.delay = (p.hx / dims.width) * 900 + Math.random() * 350;
      }
    };

    const startDissolve = (now) => {
      phase = "dissolve";
      phaseStart = now;
    };

    const draw = () => {
      ctx.clearRect(0, 0, dims.width, dims.height);
      for (const kind of [INK, SIGNAL]) {
        ctx.fillStyle = kind === INK ? colors.ink : colors.signal;
        for (const p of particles) {
          if (p.kind !== kind || p.a <= 0.01) continue;
          ctx.globalAlpha = p.a;
          ctx.fillRect(p.x, p.y, size, size);
        }
      }
      ctx.globalAlpha = 1;
    };

    const step = (now) => {
      const t = now - phaseStart;

      if (phase === "assemble" && t > 2200) {
        phase = "hold";
        phaseStart = now;
      } else if (phase === "hold" && t > HOLD_MS) {
        startDissolve(now);
      } else if (phase === "dissolve" && t > SWEEP_MS + DRIFT_MS) {
        startAssemble(now);
      }

      const sweepX = phase === "dissolve" ? (Math.min(t, SWEEP_MS) / SWEEP_MS) * (dims.width + 40) - 20 : -1;

      for (const p of particles) {
        if (phase === "assemble" && t < p.delay) continue;

        if (phase === "dissolve" && !p.drifting && p.hx < sweepX) {
          p.drifting = true;
          p.vx = 1.2 + Math.random() * 3.2;
          p.vy = -0.4 - Math.random() * 1.6;
        }

        if (p.drifting) {
          p.vx += (Math.random() - 0.35) * 0.25;
          p.vy -= 0.025;
          p.x += p.vx;
          p.y += p.vy;
          p.a = Math.max(0, p.a - 0.018);
          continue;
        }

        // Spring towards home.
        p.vx += (p.hx - p.x) * 0.075;
        p.vy += (p.hy - p.y) * 0.075;

        if (pointer.active) {
          const dx = p.x - pointer.x;
          const dy = p.y - pointer.y;
          const d2 = dx * dx + dy * dy;
          const r = 70;
          if (d2 < r * r && d2 > 0.01) {
            const d = Math.sqrt(d2);
            const f = ((r - d) / r) * 6;
            p.vx += (dx / d) * f;
            p.vy += (dy / d) * f;
          }
        }

        p.vx *= 0.76;
        p.vy *= 0.76;
        p.x += p.vx;
        p.y += p.vy;
        if (p.a < 1) p.a = Math.min(1, p.a + 0.06);
      }

      draw();
      if (visible && !document.hidden) raf = requestAnimationFrame(step);
      else raf = 0;
    };

    const resume = () => {
      if (!reduced && !raf && visible && !document.hidden) raf = requestAnimationFrame(step);
    };

    const toLocal = (e) => {
      const r = canvas.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    };
    const onMove = (e) => {
      const { x, y } = toLocal(e);
      pointer.x = x;
      pointer.y = y;
      pointer.active = true;
    };
    const onLeave = () => {
      pointer.active = false;
    };
    const onClick = () => {
      if (!reduced && (phase === "hold" || phase === "assemble")) startDissolve(performance.now());
    };

    readColors();
    let cancelled = false;
    const fontReady = document.fonts?.load ? document.fonts.load("800 100px Archivo") : Promise.resolve();
    fontReady.catch(() => {}).finally(() => {
      if (cancelled) return;
      build();
      resume();
    });

    const ro = new ResizeObserver(() => {
      if (Math.abs((wrap.clientWidth || 0) - dims.width) > 4) {
        build();
        resume();
      }
    });
    ro.observe(wrap);

    const io = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      resume();
    });
    io.observe(canvas);

    const themeObserver = new MutationObserver(() => {
      readColors();
      draw();
    });
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    document.addEventListener("visibilitychange", resume);
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerleave", onLeave);
    canvas.addEventListener("click", onClick);

    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      themeObserver.disconnect();
      document.removeEventListener("visibilitychange", resume);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerleave", onLeave);
      canvas.removeEventListener("click", onClick);
    };
  }, []);

  return (
    <div ref={wrapRef} className={`w-full ${className}`}>
      <canvas ref={canvasRef} className="block w-full cursor-crosshair" role="img" aria-label="GANShield logo" />
    </div>
  );
}
