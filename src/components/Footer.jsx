import { Link } from "react-router-dom";
import { Github } from "lucide-react";
import { Wordmark } from "./Logo";

export const Footer = () => (
  <footer className="border-t border-line">
    <div className="mx-auto flex max-w-[1200px] flex-col gap-6 px-4 py-10 md:flex-row md:items-center md:justify-between md:px-8">
      <div>
        <Wordmark />
        <p className="mt-2 max-w-md text-sm text-ink-muted">
          An intrusion detection research project from DJSCE, Mumbai University.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-ink-muted">
        <Link to="/how-it-works" className="hover:text-ink">How it works</Link>
        <Link to="/about" className="hover:text-ink">About</Link>
        <a
          href="https://github.com/AmanGupta1354/GANShield_IDS"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 hover:text-ink"
        >
          <Github size={15} /> Source on GitHub
        </a>
      </div>
    </div>
  </footer>
);
