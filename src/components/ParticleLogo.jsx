import { useEffect, useRef } from "react";
import { SHIELD_PATH } from "./Logo";
import { cssVar } from "@/lib/theme";

/**
 * The GANShield mark and wordmark drawn as square "packet" particles.
 *
 * The logo assembles once and then stays together. Particles are only
 * distorted, never released:
 *   - a slow current makes the whole logo shimmer like water,
 *   - the pointer bends and swirls the particles around it,
 *   - a click sends a ripple ring through the logo.
 * Every particle springs back to its place. With reduced motion the logo
 * is drawn once, still.
 */

const INK = 1;
const SIGNAL = 2;
const FONT = "800 100px Fraunces, Georgia, serif";

function layout(width) {
  const stacked = width < 620;
  const height = stacked ? Math.round(width * 0.66) : Math.round(Math.min(300, Math.max(170, width * 0.24)));
  return { width, height, stacked };
}

function setFont(ctx, size) {
  ctx.font = FONT.replace("100px", `${size}px`);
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
  const word = "GANShield";
  setFont(ctx, 100);
  const base = ctx.measureText(word).width;

  let markX;
  let markY;
  let textX;
  let textY;
  if (stacked) {
    const fontSize = Math.min((width * 0.9 * 100) / base, height * 0.34);
    setFont(ctx, fontSize);
    markX = (width - markW) / 2 + markW * 0.08;
    markY = 0;
    textX = (width - ctx.measureText(word).width) / 2;
    textY = height - fontSize * 0.2;
  } else {
    const gap = markW * 0.16;
    const fontSize = Math.min(((width - markW - gap) * 0.98 * 100) / base, height * 0.74);
    setFont(ctx, fontSize);
    const total = markW + gap + ctx.measureText(word).width;
    markX = (width - total) / 2;
    markY = (height - markH) / 2;
    textX = markX + markW + gap;
    textY = height / 2 + fontSize * 0.33;
  }

  // Shield (ink) with the scan slot cut out, packets (signal) in the slot.
  ctx.save();
  ctx.translate(markX, markY);
  ctx.scale(s, s);
  ctx.fillStyle = "#000";
  ctx.fill(new Path2D(SHIELD_PATH));
  ctx.clearRect(0, 17, 48, 4.2);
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
      if (data[i + 3] > 140) points.push({ x, y, kind: data[i] > 160 ? SIGNAL : INK });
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
    let colors = { ink: "#dbf4fc", signal: "#f16f1b" };
    let raf = 0;
    let visible = true;
    let start = performance.now();
    const pointer = { x: -9999, y: -9999, active: false, strength: 0 };
    const ripples = [];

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
      start = performance.now();
      particles = points.map((p) => ({
        hx: p.x,
        hy: p.y,
        kind: p.kind,
        // Assemble once from a loose cloud around the logo.
        x: reduced ? p.x : p.x + (Math.random() - 0.5) * dims.width * 0.5,
        y: reduced ? p.y : p.y + (Math.random() - 0.5) * dims.height * 1.6,
        vx: 0,
        vy: 0,
        a: reduced ? 1 : 0,
        delay: reduced ? 0 : (p.x / dims.width) * 500 + Math.random() * 400,
        heat: 0,
      }));
      draw();
    };

    const draw = () => {
      ctx.clearRect(0, 0, dims.width, dims.height);
      for (const p of particles) {
        if (p.a <= 0.01) continue;
        // Particles disturbed by the pointer warm up towards sunset orange.
        const warm = p.kind === SIGNAL || p.heat > 0.5;
        ctx.fillStyle = warm ? colors.signal : colors.ink;
        ctx.globalAlpha = p.kind === SIGNAL ? p.a : p.a * (1 - p.heat * 0.35);
        ctx.fillRect(p.x, p.y, size, size);
      }
      ctx.globalAlpha = 1;
    };

    const step = (now) => {
      const t = now - start;
      const R = Math.min(130, dims.width * 0.12);

      for (let i = ripples.length - 1; i >= 0; i--) {
        ripples[i].r += 7;
        if (ripples[i].r > dims.width) ripples.splice(i, 1);
      }
      pointer.strength += ((pointer.active ? 1 : 0) - pointer.strength) * 0.08;

      for (const p of particles) {
        if (t < p.delay) continue;

        // Slow current: the resting position itself drifts a little.
        const tx = p.hx + Math.sin(t * 0.0012 + p.hy * 0.045) * 1.6;
        const ty = p.hy + Math.cos(t * 0.0009 + p.hx * 0.02) * 1.1;
        p.vx += (tx - p.x) * 0.06;
        p.vy += (ty - p.y) * 0.06;

        let heat = 0;
        if (pointer.strength > 0.01) {
          const dx = p.x - pointer.x;
          const dy = p.y - pointer.y;
          const d2 = dx * dx + dy * dy;
          if (d2 < R * R && d2 > 0.5) {
            const d = Math.sqrt(d2);
            const f = (1 - d / R) ** 2 * pointer.strength;
            // Push outward and swirl around the pointer.
            p.vx += (dx / d) * f * 3.2 + (-dy / d) * f * 2.4;
            p.vy += (dy / d) * f * 3.2 + (dx / d) * f * 2.4;
            heat = f;
          }
        }

        for (const rp of ripples) {
          const dx = p.hx - rp.x;
          const dy = p.hy - rp.y;
          const d = Math.sqrt(dx * dx + dy * dy) || 1;
          const band = 1 - Math.abs(d - rp.r) / 26;
          if (band > 0) {
            const f = band * rp.power * Math.max(0, 1 - rp.r / dims.width);
            p.vx += (dx / d) * f;
            p.vy += (dy / d) * f;
            heat = Math.max(heat, band * 0.8);
          }
        }

        p.heat += (heat - p.heat) * 0.15;
        p.vx *= 0.8;
        p.vy *= 0.8;
        p.x += p.vx;
        p.y += p.vy;
        if (p.a < 1) p.a = Math.min(1, p.a + 0.05);
      }

      draw();
      raf = visible && !document.hidden ? requestAnimationFrame(step) : 0;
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
    const onDown = (e) => {
      if (reduced) return;
      const { x, y } = toLocal(e);
      ripples.push({ x, y, r: 0, power: 5 });
    };

    readColors();
    let cancelled = false;
    const fontReady = document.fonts?.load ? document.fonts.load(FONT) : Promise.resolve();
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
    canvas.addEventListener("pointerdown", onDown);

    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      themeObserver.disconnect();
      document.removeEventListener("visibilitychange", resume);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerleave", onLeave);
      canvas.removeEventListener("pointerdown", onDown);
    };
  }, []);

  return (
    <div ref={wrapRef} className={`w-full ${className}`}>
      <canvas ref={canvasRef} className="block w-full cursor-crosshair" role="img" aria-label="GANShield logo" />
    </div>
  );
}
