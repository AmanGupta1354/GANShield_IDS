import { Github } from "lucide-react";
import { Footer } from "../components/Footer";
import { LogoMark } from "../components/Logo";

const FACTS = [
  ["Model", "XGBoost gradient-boosted trees"],
  ["Training data", "CSE-CIC-IDS2018"],
  ["Input", "77 flow statistics per connection"],
  ["Output", "12 labels: benign and 11 attacks"],
  ["Backend", "FastAPI, Scapy, SQLite"],
  ["Frontend", "React, Vite, Recharts, Leaflet"],
];

export default function AboutPage() {
  return (
    <div className="min-h-screen bg-bg pt-16 text-ink">
      <main className="mx-auto max-w-[1000px] px-4 py-16 md:px-8">
        <LogoMark size={64} />
        <h1 className="display mt-8 text-[2.5rem] sm:text-[3.25rem]">About GANShield</h1>
        <p className="mt-5 max-w-[40rem] text-[1.0625rem] leading-relaxed text-ink-muted">
          GANShield is an intrusion detection research project from DJSCE, Mumbai University. It shows how a model
          trained on a public dataset behaves on live traffic: you run your own web app, capture the packets that
          reach it, and see every connection classified as it happens.
        </p>

        <dl className="mt-12 grid overflow-hidden rounded-[10px] border border-line sm:grid-cols-2">
          {FACTS.map(([k, v]) => (
            <div key={k} className="border-b border-line bg-surface px-5 py-4 sm:odd:border-r">
              <dt className="text-sm text-ink-muted">{k}</dt>
              <dd className="mt-1 font-semibold">{v}</dd>
            </div>
          ))}
        </dl>

        <section className="mt-14 grid gap-10 sm:grid-cols-2">
          <div>
            <h2 className="display-narrow text-[1.5rem]">Why flow-based detection</h2>
            <p className="mt-3 leading-relaxed text-ink-muted">
              Signature tools need to read the payload and know the attack in advance. A flow model only looks at
              how traffic behaves, so it keeps working on encrypted connections and can flag variations of known
              attacks that no signature matches exactly.
            </p>
          </div>
          <div>
            <h2 className="display-narrow text-[1.5rem]">What is monitored</h2>
            <p className="mt-3 leading-relaxed text-ink-muted">
              Only traffic to and from the app's own port, 8000 by default. By default capture runs on the loopback
              adapter, which sees requests made from this computer. To watch requests from other devices, pick your
              Wi-Fi or Ethernet adapter on the dashboard.
            </p>
          </div>
        </section>

        <a
          href="https://github.com/AmanGupta1354/GANShield_IDS"
          target="_blank"
          rel="noopener noreferrer"
          className="btn btn-ghost mt-12"
        >
          <Github size={16} /> View the source on GitHub
        </a>
      </main>
      <Footer />
    </div>
  );
}
