/** Parse "8000, 8080 443" into a sorted, de-duplicated list of TCP ports.
 * Returns { ports } or { error } with a message fit for the user. */
export function parsePorts(text) {
  const parts = String(text ?? "").split(/[\s,]+/).filter(Boolean);
  if (!parts.length) return { error: "Enter at least one port." };
  const ports = new Set();
  for (const part of parts) {
    const n = Number(part);
    if (!Number.isInteger(n) || n < 1 || n > 65535) {
      return { error: `"${part}" is not a port (1 to 65535).` };
    }
    ports.add(n);
  }
  if (ports.size > 20) return { error: "At most 20 ports." };
  return { ports: [...ports].sort((a, b) => a - b) };
}

export function samePorts(a = [], b = []) {
  return a.length === b.length && a.every((p, i) => p === b[i]);
}
