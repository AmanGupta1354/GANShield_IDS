import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Play, RefreshCw, Square } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useLiveDetection } from "../hooks/useLiveDetection";
import { useIpGeolocation } from "../hooks/useIpGeolocation";
import { getMe, resetBenignLogs, setMonitoredPorts } from "../services/api";
import { parsePorts, samePorts } from "@/lib/ports";
import { displayLabel, fmtNum, fmtPct, fmtTime, na } from "@/lib/format";
import { RANGES, buildTraffic } from "@/lib/traffic";
import ThreatWorldMap from "@/components/dashboard/ThreatWorldMap";
import FlowLogsTable from "@/components/dashboard/FlowLogsTable";
import BuildIntro from "@/components/dashboard/BuildIntro";

// ── Small building blocks ─────────────────────────────────────────────────────

function Panel({ id, title, aside, className = "", children }) {
  return (
    <section data-build={id} className={`panel flex min-h-0 flex-col ${className}`}>
      {(title || aside) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <h2 className="text-[0.9375rem] font-bold">{title}</h2>
          {aside}
        </header>
      )}
      <div className="min-h-0 flex-1">{children}</div>
    </section>
  );
}

function Stat({ id, label, value, note, tone }) {
  const color = tone === "danger" ? "text-danger" : tone === "safe" ? "text-safe" : "text-ink";
  return (
    <div data-build={id} className="panel px-4 py-4">
      <p className="text-sm text-ink-muted">{label}</p>
      <p className={`num display-narrow mt-1 text-[2.25rem] leading-tight ${color}`}>
        {value}
      </p>
      <p className="mt-1 truncate text-sm text-ink-faint">{note}</p>
    </div>
  );
}

function StatusDot({ on, label }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-ink-muted">
      <span
        className={`h-2 w-2 rounded-full ${on ? "bg-safe" : "bg-ink-faint"}`}
        style={on ? { animation: "live-dot 1.6s ease-in-out infinite" } : undefined}
      />
      {label}
    </span>
  );
}

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const get = (k) => payload.find((p) => p.dataKey === k)?.value ?? 0;
  return (
    <div className="panel px-3 py-2 text-sm">
      <p className="font-semibold">{label}</p>
      <p className="num text-ink-muted">{get("flows")} flows</p>
      <p className="num text-danger">{get("attacks")} attacks</p>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function Dashboard() {
  const {
    wsStatus, liveEvents, stats, logs, captureStatus, loading, error,
    startCapture, stopCapture, clearLiveEvents, refresh,
  } = useLiveDetection();
  const [selectedInterface, setSelectedInterface] = useState("");
  // null until /auth/me answers; only admins get the capture controls.
  const [isAdmin, setIsAdmin] = useState(null);

  useEffect(() => {
    getMe().then((me) => setIsAdmin(!!me.is_admin)).catch(() => setIsAdmin(false));
  }, []);
  // null = not edited, so the field mirrors the server's current ports.
  const [portsDraft, setPortsDraft] = useState(null);
  const [selectedLogId, setSelectedLogId] = useState(null);
  const [mapExpanded, setMapExpanded] = useState(false);
  const [range, setRange] = useState("hour");
  const [building, setBuilding] = useState(true);

  const mergedEvents = useMemo(() => {
    const seen = new Set();
    return [...liveEvents, ...logs].filter((row) => {
      if (seen.has(row.id)) return false;
      seen.add(row.id);
      return true;
    });
  }, [liveEvents, logs]);

  const { enrichedLogs, geoLoading } = useIpGeolocation(mergedEvents);
  const traffic = useMemo(() => buildTraffic(mergedEvents, range), [mergedEvents, range]);
  // Screen readers get the chart's totals instead of an unlabelled SVG.
  const trafficSummary = useMemo(() => {
    const flows = traffic.reduce((n, r) => n + r.flows, 0);
    const attacks = traffic.reduce((n, r) => n + r.attacks, 0);
    return `Traffic chart, ${RANGES[range].label.toLowerCase()}: ${flows} flows, ${attacks} attacks.`;
  }, [traffic, range]);
  const recent = enrichedLogs.slice(0, 14);
  const topAttacks = stats?.top_attacks ?? [];
  const maxAttack = Math.max(1, ...topAttacks.map((a) => a.count));

  const isCapturing = !!captureStatus?.packet_capture;
  const interfaces = captureStatus?.available_interfaces || [];
  const totalFlows = stats?.total_flows ?? null;
  const attacks = stats?.total_attacks ?? null;
  const benignShare = totalFlows ? (totalFlows - attacks) / totalFlows : null;
  const avgConfidence = liveEvents.length
    ? liveEvents.reduce((acc, ev) => acc + ev.confidence, 0) / liveEvents.length
    : null;

  const currentPorts = captureStatus?.monitored_ports ?? [];
  const portsText = portsDraft ?? currentPorts.join(", ");

  const handleStart = async () => {
    const { ports, error: portsError } = parsePorts(portsText);
    if (portsError) {
      window.alert(`Monitored ports: ${portsError}`);
      return;
    }
    try {
      if (!samePorts(ports, currentPorts)) await setMonitoredPorts(ports);
      setPortsDraft(null);
      await startCapture(selectedInterface || null);
    } catch (e) {
      window.alert(`Could not start capture: ${e.message}`);
    }
  };

  const handleResetBenign = async () => {
    if (!window.confirm("Delete all benign flows from the database? Attack records are kept.")) return;
    try {
      await resetBenignLogs();
      clearLiveEvents();
      setSelectedLogId(null);
      refresh();
    } catch (e) {
      window.alert(`Could not clear benign flows: ${e.message}`);
    }
  };

  const ifaceName = (captureStatus?.interface || "Loopback").toLowerCase().includes("loopback")
    ? "Loopback"
    : captureStatus.interface;
  const captureError = captureStatus?.last_error;
  const scope = `${captureStatus?.bpf_filter || "tcp port 8000"} on ${ifaceName}`;

  return (
    <div className="min-h-screen pt-16 text-ink">
      {mapExpanded && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-bg/80 p-4 backdrop-blur-sm md:p-10">
          <div className="panel h-[85vh] w-[90vw] overflow-hidden p-0">
            <ThreatWorldMap
              logs={enrichedLogs}
              selectedLogId={selectedLogId}
              onSelectLog={setSelectedLogId}
              geoLoading={geoLoading}
              isExpanded
              onToggleExpand={() => setMapExpanded(false)}
            />
          </div>
        </div>
      )}

      <div className="mx-auto max-w-[1440px] px-4 pb-12 pt-6 md:px-8">
        {/* Header and controls */}
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <h1 className="display-narrow text-[2rem]">Live monitor</h1>
            <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1">
              <StatusDot on={isCapturing} label={isCapturing ? `Capturing ${scope}` : `Capture stopped (${scope})`} />
              <StatusDot on={wsStatus === "connected"} label={wsStatus === "connected" ? "Live stream connected" : `Live stream ${wsStatus}`} />
            </div>
            {captureError && (
              <p role="alert" className="mt-2 flex items-center gap-1.5 text-sm text-danger">
                <AlertTriangle size={14} aria-hidden />
                {captureError.stopped ? "Capture stopped after repeated errors: " : "Last capture error: "}
                {captureError.message}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isAdmin === false && (
              <p className="text-sm text-ink-muted">View-only account. An admin controls capture.</p>
            )}
            {isAdmin && interfaces.length > 0 && (
              <label className="flex items-center gap-2 text-sm text-ink-muted">
                <span className="sr-only">Network interface</span>
                <select
                  value={selectedInterface}
                  onChange={(e) => setSelectedInterface(e.target.value)}
                  disabled={isCapturing}
                  className="field h-10 w-auto min-w-[12rem] pr-8 text-sm"
                >
                  <option value="">Default interface (Loopback)</option>
                  {interfaces.map((iface) => (
                    <option key={iface} value={iface}>{iface}</option>
                  ))}
                </select>
              </label>
            )}
            {isAdmin && (
            <label className="flex items-center gap-2 text-sm text-ink-muted">
              Ports
              <input
                type="text"
                inputMode="numeric"
                value={portsText}
                onChange={(e) => setPortsDraft(e.target.value)}
                disabled={isCapturing}
                className="field h-10 w-28 text-sm"
                title="TCP ports to capture, separated by commas. Applied when capture starts."
              />
            </label>
            )}
            {isAdmin && (isCapturing ? (
              <button type="button" onClick={stopCapture} className="btn btn-danger">
                <Square size={14} fill="currentColor" /> Stop capture
              </button>
            ) : (
              <button type="button" onClick={handleStart} className="btn btn-primary">
                <Play size={14} fill="currentColor" /> Start capture
              </button>
            ))}
            <button type="button" onClick={refresh} className="btn btn-ghost w-10 px-0" aria-label="Refresh data" title="Refresh data">
              <RefreshCw size={16} />
            </button>
            {isAdmin && (
              <button type="button" onClick={handleResetBenign} className="btn btn-ghost">
                Clear benign flows
              </button>
            )}
          </div>
        </div>

        {error && (
          <div role="alert" className="mt-4 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger-wash px-4 py-3 text-sm text-danger">
            <AlertTriangle size={16} className="mt-0.5 shrink-0" />
            <span>
              Can't reach the backend: {error}. Make sure it is running on port 8000.
            </span>
          </div>
        )}

        {/* Built by the intro agents */}
        <div className={`relative mt-6 ${building ? "is-building" : ""}`}>
          {building && <BuildIntro onDone={() => setBuilding(false)} />}

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat id="stat-flows" label="Flows classified" value={fmtNum(totalFlows)} note={`${fmtNum(stats?.total_benign)} benign`} />
            <Stat
              id="stat-attacks"
              label="Attacks detected"
              value={fmtNum(attacks)}
              note={stats ? `${fmtPct(stats.attack_rate)} of all flows` : "Waiting for data"}
              tone={attacks > 0 ? "danger" : undefined}
            />
            <Stat id="stat-benign" label="Benign share" value={benignShare != null ? fmtPct(benignShare) : "N/A"} note="Of every flow stored" tone="safe" />
            <Stat
              id="stat-confidence"
              label="Average confidence"
              value={avgConfidence != null ? fmtPct(avgConfidence) : "N/A"}
              note={liveEvents.length ? `Across ${liveEvents.length} live verdicts` : "No live verdicts yet"}
            />
          </div>

          <div className="mt-3 grid gap-3 lg:grid-cols-12">
            <Panel
              id="traffic"
              title="Traffic"
              className="h-[340px] lg:col-span-8"
              aside={
                <div className="flex rounded-lg border border-line p-0.5 text-sm" role="group" aria-label="Time range">
                  {Object.entries(RANGES).map(([key, r]) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setRange(key)}
                      aria-pressed={range === key}
                      className={`rounded-md px-2.5 py-1 transition-colors ${range === key ? "bg-surface-2 text-ink" : "text-ink-muted hover:text-ink"}`}
                    >
                      {r.label}
                    </button>
                  ))}
                </div>
              }
            >
              <div className="h-full px-2 pb-2 pt-3" role="img" aria-label={trafficSummary}>
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={traffic} margin={{ top: 6, right: 12, left: -18, bottom: 0 }}>
                    <defs>
                      <linearGradient id="fillFlows" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="var(--ink-muted)" stopOpacity={0.28} />
                        <stop offset="100%" stopColor="var(--ink-muted)" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="var(--line)" vertical={false} />
                    <XAxis dataKey="time" stroke="var(--ink-faint)" fontSize={12} tickLine={false} axisLine={false} minTickGap={28} />
                    <YAxis stroke="var(--ink-faint)" fontSize={12} tickLine={false} axisLine={false} allowDecimals={false} />
                    <Tooltip content={<ChartTooltip />} cursor={{ stroke: "var(--line-strong)" }} />
                    <Area type="monotone" dataKey="flows" stroke="var(--ink-muted)" strokeWidth={1.75} fill="url(#fillFlows)" isAnimationActive={false} />
                    <Area type="monotone" dataKey="attacks" stroke="var(--danger)" strokeWidth={2} fill="var(--danger-wash)" isAnimationActive={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            <Panel id="attack-types" title="Most frequent attacks" className="h-[340px] lg:col-span-4">
              {topAttacks.length ? (
                <ul className="space-y-4 p-4">
                  {topAttacks.map((a) => (
                    <li key={a.label}>
                      <div className="flex items-baseline justify-between gap-3 text-sm">
                        <span className="truncate font-semibold">{a.label}</span>
                        <span className="num text-ink-muted">{fmtNum(a.count)}</span>
                      </div>
                      <div className="mt-1.5 h-2 rounded-full bg-surface-2">
                        <div className="h-full rounded-full bg-danger" style={{ width: `${(a.count / maxAttack) * 100}%` }} />
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <div className="flex h-full flex-col items-center justify-center px-6 text-center">
                  <p className="font-semibold">No attacks recorded</p>
                  <p className="mt-1 text-sm text-ink-muted">
                    {loading ? "Loading…" : "Attack types will be ranked here as soon as one is detected."}
                  </p>
                </div>
              )}
            </Panel>

            <Panel id="map" className="h-[420px] overflow-hidden lg:col-span-8">
              <ThreatWorldMap
                logs={enrichedLogs}
                selectedLogId={selectedLogId}
                onSelectLog={setSelectedLogId}
                geoLoading={geoLoading}
                isExpanded={false}
                onToggleExpand={() => setMapExpanded(true)}
              />
            </Panel>

            <Panel
              id="live-feed"
              title="Latest verdicts"
              className="h-[420px] lg:col-span-4"
              aside={<span className="num text-sm text-ink-faint">{fmtNum(recent.length)}</span>}
            >
              {recent.length ? (
                <ul className="scroll-thin h-full overflow-y-auto">
                  {recent.map((ev) => (
                    <li key={ev.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedLogId(ev.id === selectedLogId ? null : ev.id)}
                        className={`flex w-full items-start gap-3 border-b border-line px-4 py-2.5 text-left transition-colors hover:bg-surface-2 ${
                          ev.id === selectedLogId ? "bg-signal-wash" : ""
                        }`}
                      >
                        <span className={`mt-1.5 h-2 w-2 shrink-0 ${ev.is_attack ? "bg-danger" : "bg-safe"}`} aria-hidden />
                        <span className="min-w-0 flex-1">
                          <span className={`block truncate text-sm font-semibold ${ev.is_attack ? "text-danger" : ""}`}>{displayLabel(ev)}</span>
                          <span className="num block truncate text-sm text-ink-muted">
                            {na(ev.src_ip)}:{ev.src_port ?? "?"} to port {ev.dst_port ?? "?"}
                          </span>
                        </span>
                        <span className="num shrink-0 text-right text-sm text-ink-faint">
                          {fmtPct(ev.confidence, 0)}
                          <span className="block">{fmtTime(ev.timestamp, true)}</span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <div className="flex h-full flex-col items-center justify-center px-6 text-center">
                  <p className="font-semibold">Nothing captured yet</p>
                  <p className="mt-1 text-sm text-ink-muted">Start capture, then open any page of the app to generate traffic.</p>
                </div>
              )}
            </Panel>

            <Panel id="flow-log" className="h-[560px] lg:col-span-12">
              <FlowLogsTable logs={enrichedLogs} selectedLogId={selectedLogId} onSelectLog={setSelectedLogId} loading={loading} />
            </Panel>
          </div>
        </div>
      </div>
    </div>
  );
}
