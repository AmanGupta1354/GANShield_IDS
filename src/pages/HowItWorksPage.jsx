import { Link } from "react-router-dom";
import { Footer } from "../components/Footer";

const STEPS = [
  {
    title: "Capture packets on the app's port",
    body: "When you press Start capture, Scapy begins reading packets through Npcap. A BPF filter keeps only traffic to and from the monitored port (8000 by default), so nothing else on your network card is recorded. Every 10 seconds the buffered packets are written to a capture file.",
    detail: "Backend/packet_capture.py",
  },
  {
    title: "Rebuild each conversation as a flow",
    body: "A watcher picks up every new capture file. Packets are grouped by source and destination address, port and protocol into two-way flows, always oriented from client to server. A flow ends on FIN or RST, or after 120 seconds of silence.",
    detail: "Backend/pcap_watcher.py, Backend/pcap_to_csv.py",
  },
  {
    title: "Measure 77 statistics per flow",
    body: "For each flow GANShield computes packet counts and sizes in each direction, bytes and packets per second, the gaps between packets, TCP flag counts, header lengths, window sizes, and active and idle periods. These match the CICFlowMeter features used in the CSE-CIC-IDS2018 dataset.",
    detail: "Saved to Backend/flow_output/ as CSV",
  },
  {
    title: "Classify with XGBoost",
    body: "The 78 numbers go to an XGBoost model trained on CSE-CIC-IDS2018 flows, with TableGAN-generated samples for the rarest attacks. A second model, the original one, is consulted only for SSH and FTP password attacks. Together they return one of 13 labels, benign or one of 12 attacks, and the probability of that label, shown as confidence. That dataset came from a different network, so when the model calls something an attack with low confidence (below 60% by default, set by SUSPICIOUS_CONFIDENCE), it is shown as \"Suspicious\" with its best guess in brackets instead of a definite label.",
    detail: "Backend/predictor.py, Backend/model/",
  },
  {
    title: "Store and archive",
    body: "Every verdict is written to SQLite with the source and destination and the raw features. If a capture contained any attack, its packets and flow table are moved to attack_log/ and kept. Otherwise only the newest five captures are kept.",
    detail: "Backend/ganshield.db, Backend/attack_log/",
  },
  {
    title: "Stream to the dashboard",
    body: "Each verdict is pushed over a WebSocket to every open dashboard. Counters, the traffic chart, the source map and the flow log update within seconds of the packets arriving.",
    detail: "ws://localhost:8000/ws/live",
  },
];

export default function HowItWorksPage() {
  return (
    <div className="min-h-screen pt-16 text-ink">
      <main className="mx-auto max-w-[1000px] px-4 py-16 md:px-8">
        <h1 className="display text-[2.5rem] sm:text-[3.25rem]">How it works</h1>
        <p className="mt-5 max-w-[40rem] text-[1.0625rem] leading-relaxed text-ink-muted">
          Everything below happens inside one FastAPI server process. A packet that reaches the app becomes a
          verdict on the dashboard in about 10 to 20 seconds.
        </p>

        <ol className="mt-14 border-l-2 border-line">
          {STEPS.map((s, i) => (
            <li key={s.title} className="relative pb-12 pl-8 last:pb-0 sm:pl-12">
              <span
                className="num absolute -left-[1.0625rem] top-0 grid h-8 w-8 place-items-center rounded-full border-2 border-signal bg-bg text-sm font-bold"
                aria-hidden
              >
                {i + 1}
              </span>
              <h2 className="display-narrow text-[1.5rem]">{s.title}</h2>
              <p className="mt-3 max-w-[42rem] leading-relaxed text-ink-muted">{s.body}</p>
              <p className="mt-3 text-sm text-ink-faint">{s.detail}</p>
            </li>
          ))}
        </ol>

        <section className="panel mt-16 p-6 sm:p-8">
          <h2 className="display-narrow text-[1.5rem]">What it can and cannot see</h2>
          <div className="mt-4 grid gap-6 sm:grid-cols-2">
            <div>
              <h3 className="font-bold text-safe">Can see</h3>
              <p className="mt-2 leading-relaxed text-ink-muted">
                The shape of traffic: sizes, timing, flags and rates. That works even for HTTPS, because none of it
                needs the encrypted content. Floods, slow-connection attacks and brute-force logins all have a
                distinctive shape.
              </p>
            </div>
            <div>
              <h3 className="font-bold text-danger">Cannot see</h3>
              <p className="mt-2 leading-relaxed text-ink-muted">
                What is inside a request. An SQL injection string in a form field looks like a normal request to a
                flow-based model. The separate request log records method, path and status for that reason.
              </p>
            </div>
          </div>
        </section>

        <div className="mt-12 flex flex-wrap gap-3">
          <Link to="/auth?mode=signup" className="btn btn-primary">Create an account</Link>
          <Link to="/about" className="btn btn-ghost">About the project</Link>
        </div>
      </main>
      <Footer />
    </div>
  );
}
