import { useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { Menu, Moon, Sun, X } from "lucide-react";
import { Wordmark } from "./Logo";
import { useTheme } from "@/lib/theme";
import { logoutUser } from "@/services/api";

const PUBLIC_LINKS = [
  { name: "Features", to: "/#features" },
  { name: "How it works", to: "/how-it-works" },
  { name: "About", to: "/about" },
];

export function ThemeToggle() {
  const { theme, toggleTheme } = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      onClick={toggleTheme}
      className="grid h-9 w-9 place-items-center rounded-lg border border-line text-ink-muted transition-colors hover:border-line-strong hover:text-ink"
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
    >
      {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  );
}

export const Navbar = () => {
  const location = useLocation();
  const navigate = useNavigate();
  // The mobile menu belongs to the page it was opened on, so it closes itself on navigation.
  const [openOn, setOpenOn] = useState(null);
  const open = openOn === location.pathname + location.hash;
  const setOpen = (fn) => setOpenOn(fn(open) ? location.pathname + location.hash : null);
  // Re-read on every render; the component re-renders on each route change.
  const loggedIn = !!localStorage.getItem("ganshield_token");

  const signOut = () => {
    logoutUser();
    navigate("/");
  };

  const linkClass = ({ isActive }) =>
    `rounded-md px-3 py-2 text-[0.9375rem] transition-colors ${
      isActive ? "text-ink" : "text-ink-muted hover:text-ink"
    }`;

  return (
    <header className="fixed inset-x-0 top-0 z-50 border-b border-line bg-bg/85 backdrop-blur-md">
      <nav className="mx-auto flex h-16 max-w-[1440px] items-center justify-between px-4 md:px-8">
        <Link to={loggedIn ? "/dashboard" : "/"} aria-label="GANShield home" className="text-ink">
          <Wordmark />
        </Link>

        <div className="hidden items-center gap-1 md:flex">
          {PUBLIC_LINKS.map((l) =>
            l.to.includes("#") ? (
              <Link key={l.name} to={l.to} className="rounded-md px-3 py-2 text-[0.9375rem] text-ink-muted transition-colors hover:text-ink">
                {l.name}
              </Link>
            ) : (
              <NavLink key={l.name} to={l.to} className={linkClass}>
                {l.name}
              </NavLink>
            )
          )}
          <span className="mx-2 h-5 w-px bg-line" />
          <ThemeToggle />
          {loggedIn ? (
            <>
              <NavLink to="/dashboard" className={linkClass}>
                Dashboard
              </NavLink>
              <button type="button" onClick={signOut} className="btn btn-sm btn-ghost ml-1">
                Sign out
              </button>
            </>
          ) : (
            <>
              <Link to="/auth" className="rounded-md px-3 py-2 text-[0.9375rem] text-ink-muted transition-colors hover:text-ink">
                Sign in
              </Link>
              <Link to="/auth?mode=signup" className="btn btn-sm btn-primary ml-1">
                Create account
              </Link>
            </>
          )}
        </div>

        <div className="flex items-center gap-2 md:hidden">
          <ThemeToggle />
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            className="grid h-9 w-9 place-items-center rounded-lg border border-line text-ink"
            aria-label={open ? "Close menu" : "Open menu"}
            aria-expanded={open}
          >
            {open ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </nav>

      {open && (
        <div className="border-t border-line bg-bg px-4 py-3 md:hidden">
          <div className="flex flex-col">
            {PUBLIC_LINKS.map((l) => (
              <Link key={l.name} to={l.to} className="rounded-md px-2 py-3 text-ink-muted hover:text-ink">
                {l.name}
              </Link>
            ))}
            <span className="my-2 h-px bg-line" />
            {loggedIn ? (
              <>
                <Link to="/dashboard" className="rounded-md px-2 py-3 text-ink">Dashboard</Link>
                <button type="button" onClick={signOut} className="rounded-md px-2 py-3 text-left text-danger">
                  Sign out
                </button>
              </>
            ) : (
              <>
                <Link to="/auth" className="rounded-md px-2 py-3 text-ink">Sign in</Link>
                <Link to="/auth?mode=signup" className="btn btn-primary mt-2">Create account</Link>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  );
};
