/** Merge newly fetched flow rows (newest first) into the current list,
 * dropping duplicates by id and keeping at most `cap` rows. */
export function mergeLogs(current, incoming, cap) {
  if (!incoming.length) return current;
  const seen = new Set(incoming.map((row) => row.id));
  const merged = [...incoming, ...current.filter((row) => !seen.has(row.id))];
  merged.sort((a, b) => b.id - a.id);
  return merged.slice(0, cap);
}

/** Highest row id in a list, or 0 when empty. */
export function newestId(rows) {
  return rows.reduce((max, row) => (row.id > max ? row.id : max), 0);
}
