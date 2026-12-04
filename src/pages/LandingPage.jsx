import { Link } from "react-router-dom";
import ParticleLogo from "../components/ParticleLogo";
import FeatureCylinder from "../components/FeatureCylinder";
import { Footer } from "../components/Footer";
import { ATTACK_CLASSES, FEATURES, PIPELINE } from "@/lib/content";

const GROUP_ORDER = ["Flood", "Slow", "Login", "Web", "Intrusion"];

const LandingPage = () => {
  const loggedIn = !!localStorage.getItem("ganshield_token");
  const attacks = ATTACK_CLASSES.filter((c) => c.label !== "Benign");

  return (
    <div className="min-h-screen bg-bg text-ink">
      {/* Hero: the mark is the moment. */}
      <section className="mx-auto max-w-[1200px] px-4 pb-16 pt-28 md:px-8 md:pt-32">
        <ParticleLogo />
        <div className="mt-10 grid gap-8 md:grid-cols-[1.2fr_1fr] md:items-end">
          <h1 className="display text-[2.5rem] sm:text-[3.25rem] lg:text-[4rem]">
            Watch the traffic hitting your app, one flow at a time.
          </h1>
          <div>
            <p className="max-w-[34rem] text-[1.0625rem] leading-relaxed text-ink-muted">
              GANShield captures packets on your server's port, rebuilds every connection and asks a model
              trained on CSE-CIC-IDS2018 whether it is normal traffic or one of 11 known attacks.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              {loggedIn ? (
                <Link to="/dashboard" className="btn btn-primary">Open dashboard</Link>
              ) : (
                <Link to="/auth?mode=signup" className="btn btn-primary">Create an account</Link>
              )}
              <Link to="/how-it-works" className="btn btn-ghost">See how it works</Link>
            </div>
          </div>
        </div>
      </section>

      {/* Features on a cylinder */}
      <section id="features" className="scroll-mt-20 border-t border-line py-20">
        <div className="mx-auto max-w-[1200px] px-4 md:px-8">
          <div className="grid gap-4 md:grid-cols-[1fr_1fr] md:items-end">
            <h2 className="display-narrow text-[2rem] sm:text-[2.5rem]">What it does</h2>
            <p className="max-w-[32rem] text-ink-muted">
              Eight parts work together inside one server process. Drag the cylinder, or use the arrows, to look at each.
            </p>
          </div>
        </div>
        <div className="mx-auto mt-8 max-w-[1400px] px-2">
          <FeatureCylinder items={FEATURES} />
        </div>
      </section>

      {/* Pipeline: a real sequence, so it is numbered. */}
      <section className="border-t border-line py-20">
        <div className="mx-auto max-w-[1200px] px-4 md:px-8">
          <h2 className="display-narrow text-[2rem] sm:text-[2.5rem]">From packet to verdict</h2>
          <ol className="mt-10 grid gap-px overflow-hidden rounded-[10px] border border-line bg-line md:grid-cols-5">
            {PIPELINE.map((s, i) => (
              <li key={s.title} className="bg-surface p-6">
                <span className="num text-[2.25rem] font-extrabold leading-none text-signal-text" style={{ fontStretch: "125%" }}>
                  {i + 1}
                </span>
                <h3 className="mt-4 text-lg font-bold">{s.title}</h3>
                <p className="mt-2 text-[0.9375rem] leading-relaxed text-ink-muted">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Attack classes */}
      <section className="border-t border-line py-20">
        <div className="mx-auto max-w-[1200px] px-4 md:px-8">
          <div className="grid gap-4 md:grid-cols-[1fr_1fr] md:items-end">
            <h2 className="display-narrow text-[2rem] sm:text-[2.5rem]">The 11 attacks it recognises</h2>
            <p className="max-w-[32rem] text-ink-muted">
              Anything that does not look like one of these is reported as benign, with the model's confidence next to it.
            </p>
          </div>
          <div className="mt-10 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
            {GROUP_ORDER.map((group) => (
              <div key={group}>
                <h3 className="border-b border-line pb-2 text-[0.9375rem] font-bold text-signal-text">{group}</h3>
                <ul className="mt-3 space-y-3">
                  {attacks
                    .filter((a) => a.group === group)
                    .map((a) => (
                      <li key={a.label}>
                        <p className="font-semibold">{a.label}</p>
                        <p className="text-[0.9375rem] text-ink-muted">{a.body}</p>
                      </li>
                    ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      </section>

      <Footer />
    </div>
  );
};

export default LandingPage;
