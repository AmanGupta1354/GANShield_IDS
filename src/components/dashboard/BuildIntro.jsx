import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { animate } from "framer-motion";

/**
 * "Agentic build" intro for the dashboard.
 *
 * Three cursor agents fly in, each drags out the frame of the panels it is
 * responsible for, and every panel appears as soon as its frame is drawn.
 * Panels opt in with a `data-build` attribute. The intro plays once per
 * browser session, can be skipped, and is skipped for reduced motion.
 */

const AGENTS = [
  { name: "Layout agent", color: "var(--signal)", text: "var(--signal-ink)" },
  { name: "Chart agent", color: "var(--safe)", text: "#fff" },
  { name: "Data agent", color: "var(--ink)", text: "var(--bg)" },
];

const SESSION_KEY = "ganshield_dashboard_built";

function shouldPlay() {
  try {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
    return sessionStorage.getItem(SESSION_KEY) !== "1";
  } catch {
    return false;
  }
}

function Cursor({ agent, innerRef }) {
  return (
    <div ref={innerRef} className="pointer-events-none absolute left-0 top-0 z-30" style={{ opacity: 0 }}>
      <svg width="20" height="22" viewBox="0 0 20 22" aria-hidden>
        <path
          d="M2 1.5 17.5 12l-7 1.2-3.6 6.3L2 1.5Z"
          fill={agent.color}
          stroke="var(--bg)"
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
      </svg>
      <span
        className="absolute left-4 top-5 whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-semibold"
        style={{ background: agent.color, color: agent.text }}
      >
        {agent.name}
      </span>
    </div>
  );
}

export default function BuildIntro({ onDone }) {
  const overlayRef = useRef(null);
  const rootRef = useRef(null);
  const [playing] = useState(shouldPlay);
  const [frames, setFrames] = useState([]);
  const cursorRefs = useRef([]);
  const frameRefs = useRef({});
  const skipRef = useRef(false);
  const doneRef = useRef(false);

  const revealAll = () => {
    rootRef.current?.querySelectorAll("[data-build]").forEach((el) => {
      el.dataset.built = "true";
    });
  };

  const finish = () => {
    if (doneRef.current) return;
    doneRef.current = true;
    revealAll();
    try {
      sessionStorage.setItem(SESSION_KEY, "1");
    } catch {
      /* ignore */
    }
    onDone?.();
  };

  // Hide panels before first paint so they can be "built".
  useLayoutEffect(() => {
    if (!playing) {
      onDone?.();
      return;
    }
    // The overlay sits inside the grid it builds; children commit before the
    // parent's ref is attached, so find the grid through our own node.
    const root = overlayRef.current?.parentElement;
    if (!root) return;
    rootRef.current = root;
    const base = root.getBoundingClientRect();
    const panels = [...root.querySelectorAll("[data-build]")];
    setFrames(
      panels.map((el) => {
        const r = el.getBoundingClientRect();
        return { id: el.dataset.build, el, x: r.left - base.left, y: r.top - base.top, w: r.width, h: r.height };
      })
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing]);

  useEffect(() => {
    if (!playing || frames.length === 0) return;
    const width = rootRef.current.clientWidth;
    let cancelled = false;
    const stopped = () => cancelled || skipRef.current;

    const runAgent = async (agentIndex) => {
      const cursor = cursorRefs.current[agentIndex];
      const mine = frames.filter((_, i) => i % AGENTS.length === agentIndex);
      const startX = agentIndex === 1 ? width + 40 : agentIndex === 2 ? width / 2 : -60;
      const startY = agentIndex === 2 ? -60 : 40 + agentIndex * 80;
      await animate(cursor, { x: startX, y: startY, opacity: 0 }, { duration: 0 });
      await animate(cursor, { opacity: 1 }, { duration: 0.15 });

      for (const f of mine) {
        if (stopped()) return;
        const frame = frameRefs.current[f.id];
        await animate(cursor, { x: f.x, y: f.y }, { duration: 0.42, ease: [0.3, 0.7, 0.2, 1] });
        if (stopped()) return;
        frame.style.opacity = "1";
        await Promise.all([
          animate(cursor, { x: f.x + f.w, y: f.y + f.h }, { duration: 0.5, ease: [0.4, 0, 0.2, 1] }),
          animate(frame, { width: [0, f.w], height: [0, f.h] }, { duration: 0.5, ease: [0.4, 0, 0.2, 1] }),
        ]);
        f.el.dataset.built = "true";
        animate(frame, { opacity: 0 }, { duration: 0.35, delay: 0.15 });
      }
      await animate(cursor, { x: agentIndex === 1 ? width + 60 : -80, opacity: 0 }, { duration: 0.35 });
    };

    Promise.all(AGENTS.map((_, i) => runAgent(i))).then(() => {
      if (!cancelled) finish();
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [frames, playing]);

  if (!playing) return null;

  return (
    <div ref={overlayRef} className="pointer-events-none absolute inset-0 z-20" aria-hidden>
      {frames.map((f) => (
        <div
          key={f.id}
          ref={(el) => (frameRefs.current[f.id] = el)}
          className="absolute rounded-[10px] border-2 border-dashed border-signal"
          style={{ left: f.x, top: f.y, width: 0, height: 0, opacity: 0 }}
        />
      ))}
      {AGENTS.map((a, i) => (
        <Cursor key={a.name} agent={a} innerRef={(el) => (cursorRefs.current[i] = el)} />
      ))}
      <button
        type="button"
        onClick={() => {
          skipRef.current = true;
          finish();
        }}
        className="btn btn-sm btn-ghost pointer-events-auto fixed bottom-6 right-6 z-40 bg-surface"
      >
        Skip intro
      </button>
    </div>
  );
}
