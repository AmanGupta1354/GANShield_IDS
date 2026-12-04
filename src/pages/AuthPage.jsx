import { AuthForm } from "../components/AuthForm";
import { LogoMark } from "../components/Logo";

const POINTS = [
  "Start and stop packet capture on the app's own port.",
  "See every flow labelled benign or attack, live, with a confidence score.",
  "Trace sources on a map and filter the full flow log.",
];

export default function AuthPage() {
  return (
    <div className="grid min-h-screen bg-bg pt-16 lg:grid-cols-[1fr_1fr]">
      <div className="flex items-center justify-center px-4 py-12 md:px-8">
        <AuthForm />
      </div>

      <aside className="hidden border-l border-line bg-surface lg:flex lg:flex-col lg:justify-center lg:px-16">
        <LogoMark size={88} />
        <h2 className="display mt-8 max-w-[28rem] text-[2.5rem]">Your traffic, classified as it arrives.</h2>
        <ul className="mt-8 max-w-[28rem] space-y-4">
          {POINTS.map((p) => (
            <li key={p} className="flex gap-3 text-ink-muted">
              <span className="mt-2 h-2 w-2 shrink-0 bg-signal" aria-hidden />
              {p}
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
}
