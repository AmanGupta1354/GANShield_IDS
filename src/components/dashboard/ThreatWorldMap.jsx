import { useEffect, useMemo, useState } from "react";
import { Loader2, Maximize, Minimize } from "lucide-react";
import { GeoJSON, MapContainer, Marker, Polyline, useMap } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { feature } from "topojson-client";
import worldTopo from "world-atlas/countries-50m.json";
import { displayLabel } from "@/lib/format";

// Country outlines ship with the app, so the map works offline and never
// depends on a third-party tile server (OpenStreetMap blocks some clients).
const COUNTRIES = feature(worldTopo, worldTopo.objects.countries);
// Colours come from CSS (.map-country) so they follow the theme.
const countryStyle = { className: "map-country", weight: 0.6, fillOpacity: 1 };

const DEFAULT_POSITION = [0, 18];
const DEFAULT_ZOOM = 2;

// Custom icons using standard HTML/CSS for attacks and benign traffic
const ATTACK = "var(--danger)";
const BENIGN = "var(--safe)";

const createMarkerIcon = (color, isSelected, isRelated) => {
  const size = isSelected ? 22 : isRelated ? 14 : 10;
  return L.divIcon({
    className: "map-marker",
    html: `
      <div style="position:relative;width:${size}px;height:${size}px;">
        ${isSelected ? `<div style="position:absolute;inset:0;border-radius:50%;border:2px solid ${color};animation:marker-pulse 1.8s infinite;"></div>` : ""}
        <div style="position:absolute;inset:0;border-radius:50%;background:${color};border:2px solid var(--surface);opacity:${isSelected || isRelated ? 1 : 0.85};"></div>
      </div>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
};

function MapTooltip({ log, geo, x, y }) {
  if (!log) return null;
  return (
    <div className="panel pointer-events-none fixed z-[10000] max-w-xs px-3 py-2.5 text-sm" style={{ left: x + 14, top: y + 14 }}>
      <p className={`font-semibold ${log.is_attack ? "text-danger" : "text-safe"}`}>{displayLabel(log)}</p>
      <p className="mt-0.5 text-ink-muted">{geo?.label || "Local / private"}</p>
      <p className="num text-ink-muted">{log.src_ip} to {log.dst_ip || "N/A"}</p>
      <p className="num mt-1">{(log.confidence * 100).toFixed(1)}% confidence</p>
    </div>
  );
}

// Helper component to handle auto-panning and zooming when a log is selected
function MapController({ selectedLog, defaultCenter, defaultZoom }) {
  const map = useMap();

  useEffect(() => {
    if (selectedLog?.srcGeo?.lat != null && selectedLog.srcGeo.lon != null) {
      map.flyTo([selectedLog.srcGeo.lat, selectedLog.srcGeo.lon], Math.max(map.getZoom(), 4), {
        animate: true,
        duration: 1.5,
      });
    } else if (!selectedLog) {
      map.flyTo(defaultCenter, defaultZoom, {
        animate: true,
        duration: 1.5,
      });
    }
  }, [selectedLog, map, defaultCenter, defaultZoom]);

  return null;
}

// Helper component to handle map container resizing
function MapResizer() {
  const map = useMap();
  useEffect(() => {
    const observer = new ResizeObserver(() => {
      map.invalidateSize();
    });
    const container = map.getContainer();
    observer.observe(container);
    return () => observer.disconnect();
  }, [map]);
  return null;
}

export default function ThreatWorldMap({
  logs,
  selectedLogId,
  onSelectLog,
  geoLoading,
  isExpanded,
  onToggleExpand,
}) {
  const [hovered, setHovered] = useState(null);
  const [tooltipPos, setTooltipPos] = useState({ x: 0, y: 0 });

  const mappable = useMemo(
    () =>
      logs.filter(
        (log) =>
          // Private addresses only carry coordinates when the backend
          // places them at the configured site (SITE_LAT / SITE_LON).
          log.srcGeo?.lat != null &&
          log.srcGeo?.lon != null
      ),
    [logs]
  );

  const attackCount = useMemo(
    () => mappable.filter((log) => log.is_attack).length,
    [mappable]
  );

  const selectedLog = useMemo(
    () => logs.find((log) => log.id === selectedLogId) || null,
    [logs, selectedLogId]
  );

  const connectionLine = useMemo(() => {
    if (!selectedLog) return null;
    const src = selectedLog.srcGeo;
    const dst = selectedLog.dstGeo;
    if (
      src?.lat != null &&
      src?.lon != null &&
      dst?.lat != null &&
      dst?.lon != null &&
      (src.lat !== dst.lat || src.lon !== dst.lon)
    ) {
      return [
        [src.lat, src.lon],
        [dst.lat, dst.lon],
      ];
    }
    return null;
  }, [selectedLog]);

  const relatedIds = useMemo(() => {
    if (!selectedLog) return new Set();
    const ids = new Set([selectedLog.id]);
    logs.forEach((log) => {
      if (
        log.src_ip === selectedLog.src_ip ||
        log.dst_ip === selectedLog.src_ip ||
        (selectedLog.dst_ip &&
          (log.src_ip === selectedLog.dst_ip || log.dst_ip === selectedLog.dst_ip))
      ) {
        ids.add(log.id);
      }
    });
    return ids;
  }, [logs, selectedLog]);


  return (
    <div className="relative h-full min-h-0 w-full overflow-hidden">
      <div className="panel absolute left-3 top-3 z-[1000] px-3 py-2 text-sm">
        <p className="font-bold">Traffic sources</p>
        <p className="num mt-0.5 text-ink-muted">
          {geoLoading ? (
            <span className="inline-flex items-center gap-1.5">
              <Loader2 size={13} className="animate-spin" /> Looking up addresses…
            </span>
          ) : (
            `${mappable.length} of ${logs.length} flows mapped`
          )}
        </p>
        <div className="mt-2 flex gap-4 text-ink-muted">
          <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-danger" />Attack {attackCount}</span>
          <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-safe" />Benign {mappable.length - attackCount}</span>
        </div>
      </div>

      <div className="absolute right-3 top-3 z-[1000] flex gap-2">
        {selectedLog && (
          <button type="button" onClick={() => onSelectLog(null)} className="btn btn-sm btn-ghost bg-surface">
            Clear selection
          </button>
        )}
        {onToggleExpand && (
          <button
            type="button"
            onClick={onToggleExpand}
            className="btn btn-sm btn-ghost w-[2.125rem] bg-surface px-0"
            aria-label={isExpanded ? "Exit full screen" : "Full screen map"}
            title={isExpanded ? "Exit full screen" : "Full screen map"}
          >
            {isExpanded ? <Minimize size={15} /> : <Maximize size={15} />}
          </button>
        )}
      </div>

      <MapContainer center={DEFAULT_POSITION} zoom={DEFAULT_ZOOM} minZoom={1} maxZoom={7} className="h-full w-full" zoomControl={false} attributionControl={false} maxBounds={[[-85, -200], [85, 200]]}>
        <MapResizer />
        <GeoJSON data={COUNTRIES} style={countryStyle} interactive={false} />
        <MapController selectedLog={selectedLog} defaultCenter={DEFAULT_POSITION} defaultZoom={DEFAULT_ZOOM} />
        {connectionLine && <Polyline positions={connectionLine} color="#f16f1b" weight={2} opacity={0.9} dashArray="5, 8" />}
        {mappable.map((log) => {
          const isSelected = log.id === selectedLogId;
          return (
            <Marker
              key={log.id}
              position={[log.srcGeo.lat, log.srcGeo.lon]}
              icon={createMarkerIcon(log.is_attack ? ATTACK : BENIGN, isSelected, relatedIds.has(log.id))}
              eventHandlers={{
                click: () => onSelectLog(isSelected ? null : log.id),
                mouseover: (e) => {
                  setHovered(log);
                  setTooltipPos({ x: e.originalEvent.clientX, y: e.originalEvent.clientY });
                },
                mousemove: (e) => setTooltipPos({ x: e.originalEvent.clientX, y: e.originalEvent.clientY }),
                mouseout: () => setHovered(null),
              }}
            />
          );
        })}
      </MapContainer>

      <MapTooltip log={hovered} geo={hovered?.srcGeo} x={tooltipPos.x} y={tooltipPos.y} />

      {!geoLoading && mappable.length === 0 && (
        <div className="pointer-events-none absolute inset-x-0 bottom-4 z-[1000] flex justify-center px-4">
          <div className="panel max-w-md px-4 py-3 text-center text-sm">
            <p className="font-semibold">No public addresses to map yet</p>
            <p className="mt-1 text-ink-muted">
              Traffic from this machine or your local network is private, so it is listed in the flow log instead.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
