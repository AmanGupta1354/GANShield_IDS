import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

/**
 * Cards placed around a 3D cylinder. It turns slowly on its own, can be
 * dragged, and snaps to a card with the arrow buttons or arrow keys.
 * Auto-rotation pauses while the pointer is over it, while it has focus,
 * and for anyone who prefers reduced motion.
 */
export default function FeatureCylinder({ items }) {
  const count = items.length;
  const stageRef = useRef(null);
  const ringRef = useRef(null);
  const cardRefs = useRef([]);
  const angleRef = useRef(0);
  const targetRef = useRef(null);
  const pausedRef = useRef(false);
  const dragRef = useRef(null);
  const [dims, setDims] = useState({ card: 300, radius: 480 });
  const [active, setActive] = useState(0);

  const step = 360 / count;

  // Size the cylinder to the stage width.
  useEffect(() => {
    const el = stageRef.current;
    const measure = () => {
      const w = el.clientWidth;
      const card = w < 520 ? Math.min(230, w * 0.6) : w < 900 ? 270 : 300;
      const radius = Math.round(card / 2 / Math.tan(Math.PI / count) + (w < 520 ? 14 : 34));
      setDims({ card, radius });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [count]);

  const apply = useCallback(() => {
    const angle = angleRef.current;
    if (ringRef.current) {
      ringRef.current.style.transform = `translateZ(${-dims.radius}px) rotateY(${-angle}deg)`;
    }
    let best = 0;
    let bestCos = -2;
    cardRefs.current.forEach((card, i) => {
      if (!card) return;
      const rel = ((i * step - angle) * Math.PI) / 180;
      const c = Math.cos(rel);
      // Front card fully visible, the far side fades to a ghost.
      const t = Math.min(1, Math.max(0, (c + 0.1) / 0.8));
      card.style.opacity = String(c > 0.7 ? 1 : 0.07 + 0.93 * t ** 2);
      card.style.pointerEvents = c > 0.6 ? "auto" : "none";
      if (c > bestCos) {
        bestCos = c;
        best = i;
      }
    });
    setActive((prev) => (prev === best ? prev : best));
  }, [dims.radius, step]);

  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let last = performance.now();
    const tick = (now) => {
      const dt = Math.min(64, now - last);
      last = now;
      if (targetRef.current != null) {
        const diff = targetRef.current - angleRef.current;
        if (Math.abs(diff) < 0.05) {
          angleRef.current = targetRef.current;
          targetRef.current = null;
        } else {
          angleRef.current += diff * Math.min(1, dt * 0.009);
        }
      } else if (!reduced && !pausedRef.current && !dragRef.current) {
        angleRef.current += dt * 0.006;
      }
      apply();
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [apply]);

  const goTo = (delta) => {
    const base = targetRef.current ?? angleRef.current;
    const snapped = Math.round(base / step) * step;
    targetRef.current = snapped + delta * step;
  };

  const onPointerDown = (e) => {
    dragRef.current = { x: e.clientX, angle: angleRef.current, moved: false };
    targetRef.current = null;
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e) => {
    const d = dragRef.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    if (Math.abs(dx) > 3) d.moved = true;
    angleRef.current = d.angle - dx * 0.25;
  };
  const onPointerUp = () => {
    if (!dragRef.current) return;
    dragRef.current = null;
    targetRef.current = Math.round(angleRef.current / step) * step;
  };

  const onKeyDown = (e) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      goTo(1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      goTo(-1);
    }
  };

  return (
    <div>
      <div
        ref={stageRef}
        className="relative h-[420px] w-full touch-pan-y select-none overflow-hidden sm:h-[440px]"
        style={{ perspective: "1600px", perspectiveOrigin: "50% 40%" }}
        onPointerEnter={() => (pausedRef.current = true)}
        onPointerLeave={() => {
          pausedRef.current = false;
          onPointerUp();
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onFocus={() => (pausedRef.current = true)}
        onBlur={() => (pausedRef.current = false)}
        onKeyDown={onKeyDown}
        tabIndex={0}
        role="region"
        aria-roledescription="carousel"
        aria-label="What GANShield does. Use the left and right arrow keys to turn."
      >
        <div
          ref={ringRef}
          className="absolute left-1/2 top-6"
          style={{ transformStyle: "preserve-3d", width: 0, height: 0 }}
        >
          {items.map((item, i) => {
            const Icon = item.icon;
            return (
              <article
                key={item.title}
                ref={(el) => (cardRefs.current[i] = el)}
                aria-hidden={i !== active}
                className="panel absolute flex flex-col p-6"
                data-cyl-card
                style={{
                  width: dims.card,
                  height: 360,
                  left: -dims.card / 2,
                  transform: `rotateY(${i * step}deg) translateZ(${dims.radius}px)`,
                  backfaceVisibility: "visible",
                }}
              >
                <div className="flex items-start justify-between">
                  <span className="grid h-10 w-10 place-items-center rounded-lg bg-signal-wash text-signal-text">
                    <Icon size={20} strokeWidth={1.8} />
                  </span>
                  <span className="num text-sm text-ink-faint">
                    {i + 1}/{count}
                  </span>
                </div>
                <h3 className="display-narrow mt-6 text-[1.375rem]">{item.title}</h3>
                <p className="mt-3 text-[0.9375rem] leading-relaxed text-ink-muted">{item.body}</p>
                <p className="mt-auto border-t border-line pt-4 text-sm text-ink">{item.spec}</p>
              </article>
            );
          })}
        </div>
      </div>

      <div className="mt-2 flex items-center justify-center gap-3">
        <button type="button" onClick={() => goTo(-1)} className="btn btn-ghost h-10 w-10 p-0" aria-label="Previous feature">
          <ChevronLeft size={18} />
        </button>
        <p className="num min-w-[14rem] text-center text-[0.9375rem] text-ink-muted" aria-live="polite">
          {items[active]?.title}
        </p>
        <button type="button" onClick={() => goTo(1)} className="btn btn-ghost h-10 w-10 p-0" aria-label="Next feature">
          <ChevronRight size={18} />
        </button>
      </div>
    </div>
  );
}
