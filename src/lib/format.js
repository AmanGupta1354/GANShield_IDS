/** Backend timestamps are UTC but may lack a zone suffix. Returns ms or null. */
export function parseTs(ts) {
  if (!ts) return null;
  const str = ts.endsWith("Z") || ts.includes("+") ? ts : `${ts}Z`;
  const t = new Date(str).getTime();
  return Number.isNaN(t) ? null : t;
}

export function fmtTime(ts, timeOnly = false) {
  const t = parseTs(ts);
  if (t == null) return "N/A";
  const d = new Date(t);
  return timeOnly
    ? d.toLocaleTimeString("en-GB", { hour12: false })
    : d.toLocaleString("en-GB", { hour12: false });
}

export function fmtPct(value, digits = 1) {
  if (value == null || Number.isNaN(value)) return "N/A";
  return `${(value * 100).toFixed(digits)}%`;
}

export function fmtNum(value) {
  if (value == null || Number.isNaN(value)) return "N/A";
  return Number(value).toLocaleString();
}

export function na(value, formatter) {
  if (value == null || value === "") return "N/A";
  return formatter ? formatter(value) : value;
}
