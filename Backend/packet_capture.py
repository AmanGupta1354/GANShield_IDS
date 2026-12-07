import threading
import os
import time
from pathlib import Path
from datetime import datetime
from scapy.all import sniff, wrpcap, IFACES
from config import settings
import logging

logger = logging.getLogger(__name__)


def resolve_interface(iface: str) -> str:
    """Map GUID / friendly name to a Scapy/Npcap adapter name Windows can open."""
    if not iface:
        iface = settings.CAPTURE_INTERFACE

    # Dashboard dropdown may send "WiFi 2 (192.168.1.3)"
    iface = iface.split(" (")[0].strip()

    # Npcap exposes loopback as a device path; show a stable, readable name
    # in the dashboard while resolving it back to Scapy's device key here.
    if iface.lower() in {"loopback", "npcap loopback adapter", "loopback pseudo-interface 1"}:
        for key, info in IFACES.items():
            if "loopback" in str(key).lower() or "loopback" in str(info.name).lower():
                return str(key)
        raise ValueError("Npcap loopback adapter is unavailable to Scapy")

    if iface in IFACES:
        return str(iface)

    for key, info in IFACES.items():
        if (
            info.name == iface
            or str(key) == iface
            or getattr(info, "network_name", None) == iface
        ):
            return str(key)

    return iface


class PacketCapture:
    """
    Captures live packets from a NIC using Scapy, scoped to the ports this
    application listens on via a BPF filter (settings.CAPTURE_BPF_FILTER) —
    i.e. it monitors traffic entering/leaving THIS app, not the whole NIC.
    Dumps PCAP files every `interval` seconds so the flow extractor can
    process them.

    Why not flush more often?  A flow row is only produced once the flow is
    COMPLETE (TCP FIN/RST seen, or timeout). Flushing too often means most
    flows are still open when the PCAP is written -> 0 rows extracted.
    ~10s is a reasonable balance for short-lived HTTP flows; tune via
    settings.PCAP_FLUSH_INTERVAL_S if flows are being cut short.
    """

    def __init__(self, interface: str = None, interval: int = None, bpf_filter: str = None):
        self.interface = interface or settings.CAPTURE_INTERFACE
        self.interval = interval or settings.PCAP_FLUSH_INTERVAL_S
        self.bpf_filter = bpf_filter or settings.CAPTURE_BPF_FILTER
        self.running = False
        self.thread: threading.Thread = None
        self.packets = []
        self.lock = threading.Lock()
        self._consecutive_errors = 0
        self.last_error = None  # {"message", "at", "stopped"} for /capture/status
        Path(settings.CAPTURE_PCAP_DIR).mkdir(parents=True, exist_ok=True)

    def _packet_handler(self, pkt):
        with self.lock:
            self.packets.append(pkt)

    def _flush_pcap(self):
        """Write captured packets to PCAP file and clear buffer."""
        with self.lock:
            if not self.packets:
                return None
            pkts = list(self.packets)
            self.packets.clear()

        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        pcap_path = os.path.join(settings.CAPTURE_PCAP_DIR, f"capture_{ts}.pcap")
        wrpcap(pcap_path, pkts)
        logger.info(f"PCAP saved: {pcap_path} ({len(pkts)} packets)")
        return pcap_path

    def _capture_loop(self):
        while self.running:
            try:
                sniff(
                    iface=self.interface,
                    filter=self.bpf_filter,
                    prn=self._packet_handler,
                    store=False,
                    timeout=self.interval,
                    stop_filter=lambda p: not self.running,
                )
                self._consecutive_errors = 0
            except Exception as exc:
                self._consecutive_errors += 1
                self.last_error = {
                    # Full exception text only in DEBUG; it stays in the server log.
                    "message": f"{type(exc).__name__}: {exc}" if settings.DEBUG
                    else f"{type(exc).__name__} (see server log)",
                    "at": datetime.utcnow().isoformat(),
                    "stopped": self._consecutive_errors >= 5,
                }
                logger.exception(
                    "Packet capture error on interface %s (attempt %d)",
                    self.interface, self._consecutive_errors,
                )
                if self._consecutive_errors >= 5:
                    logger.error("Too many consecutive capture errors — stopping capture.")
                    self.running = False
                    break
                time.sleep(min(2 ** self._consecutive_errors, 30))
                continue
            self._flush_pcap()

    def start(self):
        if self.running:
            logger.warning("Packet capture already running.")
            return
        self.interface = resolve_interface(self.interface)
        if self.interface not in IFACES:
            raise ValueError(
                f"Capture interface '{self.interface}' is not available to Scapy. "
                f"Available interfaces: {', '.join(str(key) for key in IFACES)}"
            )
        self.running = True
        self._consecutive_errors = 0
        self.last_error = None
        self.thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.thread.start()
        logger.info(
            f"Packet capture started on interface: {self.interface} "
            f"| filter: '{self.bpf_filter}' | flush every {self.interval}s"
        )

    def stop(self):
        self.running = False
        logger.info("Packet capture stopped.")

    def is_running(self) -> bool:
        return self.running

    def get_interfaces(self) -> list:
        seen = set()
        result = []
        for key, info in IFACES.items():
            raw_name = getattr(info, "name", None)
            ip = getattr(info, "ip", None)
            if not raw_name:
                continue
            is_loopback = "loopback" in str(key).lower() or "loopback" in raw_name.lower()
            if is_loopback:
                name = "Loopback"
            else:
                # Newer Scapy builds put the \Device\NPF_{...} path in
                # network_name; fall back to the friendly name ("Wi-Fi").
                name = getattr(info, "network_name", None) or ""
                if not name or name.startswith("\\Device"):
                    name = raw_name
                if name.startswith("\\Device"):
                    continue
            if name in seen:
                continue
            # 169.254.x.x = no network (disconnected adapter), nothing to capture.
            if ip and ip != "0.0.0.0" and not ip.startswith("169.254."):
                result.append(f"{name} ({ip})")
                seen.add(name)
        return result


packet_capture = PacketCapture()
