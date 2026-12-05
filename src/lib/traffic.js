import { parseTs } from "./format.js";

export const RANGES = {
  hour: { label: "Last hour", buckets: 60, size: 60_000, fmt: (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}` },
  day: { label: "Last 24 hours", buckets: 24, size: 3_600_000, fmt: (d) => `${pad(d.getHours())}:00` },
};

function pad(n) {
  return String(n).padStart(2, "0");
}

/** Bucket flow events into per-minute (hour) or per-hour (day) counts, oldest first. */
export function buildTraffic(events, rangeKey, now = Date.now()) {
  const { buckets, size, fmt } = RANGES[rangeKey];
  const end = Math.floor(now / size) * size + size;
  const rows = Array.from({ length: buckets }, (_, i) => ({
    time: fmt(new Date(end - (buckets - i) * size)),
    flows: 0,
    attacks: 0,
  }));
  for (const ev of events) {
    const ts = parseTs(ev.timestamp);
    if (ts == null) continue;
    const idx = buckets - 1 - Math.floor((end - 1 - ts) / size);
    if (idx < 0 || idx >= buckets) continue;
    rows[idx].flows += 1;
    if (ev.is_attack) rows[idx].attacks += 1;
  }
  return rows;
}
