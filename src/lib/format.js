/** Backend timestamps are UTC but may lack a zone suffix. Returns ms or null. */
export function parseTs(ts) {
  if (!ts) return null;
  const str = /(Z|[+-]\d{2}:?\d{2})$/i.test(ts) ? ts : `${ts}Z`;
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

/** A verdict's label, shown as "Suspicious (<class>)" when the model was unsure. */
export function displayLabel(row) {
  if (!row?.label) return "N/A";
  return row.suspicious ? `Suspicious (${row.label})` : row.label;
}

export function na(value, formatter) {
  if (value == null || value === "") return "N/A";
  return formatter ? formatter(value) : value;
}
