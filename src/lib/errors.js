// FastAPI returns `detail` as a string for HTTPException, but as a list of
// {loc, msg} objects for 422 validation errors. Turn both into one sentence.
export function describeError(detail, status) {
  if (!detail) return `Request failed (HTTP ${status})`;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null;
        const msg = (d.msg || "is invalid").replace(/^value is not a valid email address: /i, "");
        return field && field !== "body" ? `${field[0].toUpperCase()}${field.slice(1)}: ${msg}` : msg;
      })
      .join(" ");
  }
  return JSON.stringify(detail);
}
