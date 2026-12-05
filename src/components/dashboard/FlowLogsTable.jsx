import { useEffect, useMemo, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { displayLabel, fmtPct, fmtTime, na } from "@/lib/format";

const COLUMNS = ["ID", "Time", "Verdict", "Source", "Location", "Destination", "Confidence"];

export default function FlowLogsTable({ logs, selectedLogId, onSelectLog, loading }) {
  const scrollRef = useRef(null);
  const rowRefs = useRef({});
  const [search, setSearch] = useState("");
  const [attacksOnly, setAttacksOnly] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return logs.filter((row) => {
      if (attacksOnly && !row.is_attack) return false;
      if (!q) return true;
      return [row.id, displayLabel(row), row.src_ip, row.dst_ip, row.srcGeo?.label, row.dst_port]
        .filter((v) => v != null)
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  }, [logs, search, attacksOnly]);

  const attackCount = useMemo(() => filtered.filter((r) => r.is_attack).length, [filtered]);

  useEffect(() => {
    const row = rowRefs.current[selectedLogId];
    const box = scrollRef.current;
    if (!row || !box) return;
    const top = row.offsetTop;
    if (top < box.scrollTop + 40 || top + row.offsetHeight > box.scrollTop + box.clientHeight) {
      row.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [selectedLogId]);

  const clearFilters = () => {
    setSearch("");
    setAttacksOnly(false);
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <h2 className="text-[0.9375rem] font-bold">Flow log</h2>
          <p className="num text-sm text-ink-muted">
            {loading ? "Loading…" : `${filtered.length.toLocaleString()} shown, ${attackCount.toLocaleString()} attacks`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search IP, port, verdict"
              aria-label="Search flows"
              className="field h-9 w-64 pl-9 pr-8 text-sm"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch("")}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-ink-faint hover:text-ink"
                aria-label="Clear search"
              >
                <X size={14} />
              </button>
            )}
          </div>
          <label className="flex h-9 cursor-pointer items-center gap-2 rounded-lg border border-line px-3 text-sm">
            <input
              type="checkbox"
              checked={attacksOnly}
              onChange={(e) => setAttacksOnly(e.target.checked)}
              className="accent-[var(--danger)]"
            />
            Attacks only
          </label>
        </div>
      </header>

      <div ref={scrollRef} className="scroll-thin min-h-0 flex-1 overflow-auto">
        <table className="w-full min-w-[900px] border-collapse text-left text-sm">
          <thead className="glass sticky top-0 z-10">
            <tr>
              {COLUMNS.map((c) => (
                <th key={c} scope="col" className="whitespace-nowrap border-b border-line px-4 py-2.5 font-semibold text-ink-muted">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.length > 0 ? (
              filtered.map((row) => {
                const selected = row.id === selectedLogId;
                const location = row.srcGeo ? row.srcGeo.label : row.src_ip ? "Looking up…" : "N/A";
                return (
                  <tr
                    key={row.id}
                    ref={(el) => (rowRefs.current[row.id] = el)}
                    onClick={() => onSelectLog(selected ? null : row.id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelectLog(selected ? null : row.id);
                      }
                    }}
                    tabIndex={0}
                    aria-current={selected ? "true" : undefined}
                    aria-label={`Flow ${row.id}: ${displayLabel(row)} from ${row.src_ip || "unknown"}. Press Enter to ${selected ? "deselect" : "show on the map"}.`}
                    className={`cursor-pointer border-b border-line transition-colors ${
                      selected ? "bg-signal-wash" : "hover:bg-surface-2"
                    }`}
                  >
                    <td className="num whitespace-nowrap px-4 py-2 text-ink-faint">{row.id}</td>
                    <td className="num whitespace-nowrap px-4 py-2 text-ink-muted">{fmtTime(row.timestamp)}</td>
                    <td className="max-w-[220px] px-4 py-2">
                      <span
                        className={`inline-flex max-w-full items-center gap-2 rounded-md px-2 py-0.5 font-semibold ${
                          row.is_attack ? "bg-danger-wash text-danger" : "bg-safe-wash text-safe"
                        }`}
                        title={displayLabel(row)}
                      >
                        <span className="truncate">{displayLabel(row)}</span>
                      </span>
                    </td>
                    <td className="num whitespace-nowrap px-4 py-2">
                      {na(row.src_ip)}
                      <span className="text-ink-faint">:{row.src_port ?? "?"}</span>
                    </td>
                    <td className="max-w-[160px] truncate px-4 py-2 text-ink-muted" title={location}>{location}</td>
                    <td className="num whitespace-nowrap px-4 py-2">
                      {na(row.dst_ip)}
                      <span className="text-ink-faint">:{row.dst_port ?? "?"}</span>
                    </td>
                    <td className="num whitespace-nowrap px-4 py-2">{row.confidence != null ? fmtPct(row.confidence) : "N/A"}</td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan={COLUMNS.length} className="px-4 py-14 text-center text-ink-muted">
                  {loading ? (
                    "Connecting to the backend…"
                  ) : logs.length === 0 ? (
                    "No flows yet. Start capture to begin collecting traffic."
                  ) : (
                    <>
                      No flows match these filters.{" "}
                      <button type="button" onClick={clearFilters} className="link">Clear filters</button>
                    </>
                  )}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
