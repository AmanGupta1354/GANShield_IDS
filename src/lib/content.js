import { Archive, Cpu, Filter, Globe2, Layers, Radio, ScrollText, Waypoints } from "lucide-react";

export const FEATURES = [
  {
    icon: Filter,
    title: "Port-scoped capture",
    body: "Only packets to and from the app's own port are captured, so the rest of the network card is left alone.",
    spec: "BPF filter: tcp port 8000",
  },
  {
    icon: Waypoints,
    title: "Flow reconstruction",
    body: "Packets are grouped into two-way conversations and timed in pure Python. No Java or tcpdump needed.",
    spec: "120 s flow timeout",
  },
  {
    icon: Layers,
    title: "77 traffic statistics",
    body: "Packet sizes, gaps between packets, TCP flags and window sizes: the same features CICFlowMeter computes.",
    spec: "78 features per flow",
  },
  {
    icon: Cpu,
    title: "XGBoost classifier",
    body: "A gradient-boosted model trained on CSE-CIC-IDS2018 labels every flow and reports how sure it is.",
    spec: "15 classes, 1 benign",
  },
  {
    icon: Radio,
    title: "Live stream",
    body: "Each verdict reaches the dashboard over a WebSocket a few seconds after the packets were seen.",
    spec: "New capture every 10 s",
  },
  {
    icon: ScrollText,
    title: "Request log",
    body: "Every HTTP request is recorded with method, path, status and latency, next to the flow verdicts.",
    spec: "Last 5,000 requests",
  },
  {
    icon: Globe2,
    title: "Source map",
    body: "Public source addresses are located and plotted, so you can see where traffic is coming from.",
    spec: "Private IPs stay local",
  },
  {
    icon: Archive,
    title: "Evidence archive",
    body: "Any capture that contained an attack is kept permanently, with its packets and its flow table.",
    spec: "Saved to attack_log/",
  },
];

export const PIPELINE = [
  { title: "Capture", body: "Scapy reads packets on the monitored port through Npcap and writes a capture file every 10 seconds." },
  { title: "Rebuild flows", body: "Packets are grouped into client-to-server conversations and 78 statistics are computed for each." },
  { title: "Classify", body: "The XGBoost model labels each flow as benign or as one of 14 attack types, with a confidence score." },
  { title: "Store", body: "Every verdict is saved to SQLite. Captures that contained an attack are archived for evidence." },
  { title: "Stream", body: "Verdicts are pushed to every open dashboard over a WebSocket and appear in charts, map and log." },
];

export const ATTACK_CLASSES = [
  { label: "Benign", group: "Normal", body: "Ordinary traffic." },
  { label: "DDoS attacks-LOIC-HTTP", group: "Flood", body: "HTTP flood from many sources using LOIC." },
  { label: "DDOS attack-HOIC", group: "Flood", body: "High-rate HTTP flood from many sources using HOIC." },
  { label: "DDOS attack-LOIC-UDP", group: "Flood", body: "UDP packet flood from many sources using LOIC." },
  { label: "DoS attacks-Hulk", group: "Flood", body: "Floods the server with unique, uncached HTTP requests." },
  { label: "DoS attacks-GoldenEye", group: "Flood", body: "Keeps many HTTP connections busy with keep-alive abuse." },
  { label: "DoS attacks-Slowloris", group: "Slow", body: "Holds connections open by sending headers very slowly." },
  { label: "DoS attacks-SlowHTTPTest", group: "Slow", body: "Slow request bodies or slow reads that tie up workers." },
  { label: "SSH-Bruteforce", group: "Login", body: "Repeated password guesses against SSH." },
  { label: "FTP-BruteForce", group: "Login", body: "Repeated password guesses against FTP." },
  { label: "SQL Injection", group: "Web", body: "Malicious SQL sent in web requests." },
  { label: "Brute Force -Web", group: "Web", body: "Repeated login attempts against a web application." },
  { label: "Brute Force -XSS", group: "Web", body: "Automated cross-site scripting payloads sent to a web app." },
  { label: "Bot", group: "Intrusion", body: "Infected machine talking to its controller." },
  { label: "Infilteration", group: "Intrusion", body: "Activity from inside the network after a breach." },
];
