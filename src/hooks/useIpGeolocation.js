import { useEffect, useMemo, useState } from "react";
import { fetchGeoBatch } from "../services/api";

export function useIpGeolocation(logs) {
  const [geoByIp, setGeoByIp] = useState({});
  const [loadedKey, setLoadedKey] = useState("");
  const [geoError, setGeoError] = useState(null);

  const ipKey = useMemo(() => {
    const ips = new Set();
    logs.forEach((log) => {
      if (log.src_ip) ips.add(log.src_ip);
      if (log.dst_ip) ips.add(log.dst_ip);
    });
    return [...ips].sort().join(",");
  }, [logs]);

  useEffect(() => {
    const ips = ipKey ? ipKey.split(",") : [];
    if (!ips.length) return undefined;

    let cancelled = false;

    fetchGeoBatch(ips)
      .then((data) => {
        if (cancelled) return;
        setGeoByIp((prev) => ({ ...prev, ...data }));
        setGeoError(null);
      })
      .catch((err) => {
        if (!cancelled) setGeoError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoadedKey(ipKey);
      });

    return () => {
      cancelled = true;
    };
  }, [ipKey]);

  const geoLoading = !!ipKey && loadedKey !== ipKey;

  const enrichedLogs = useMemo(
    () =>
      logs.map((log) => ({
        ...log,
        srcGeo: geoByIp[log.src_ip] || null,
        dstGeo: geoByIp[log.dst_ip] || null,
      })),
    [logs, geoByIp]
  );

  return { geoByIp, geoLoading, geoError, enrichedLogs };
}
