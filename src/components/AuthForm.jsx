import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { loginUser, registerUser } from "../services/api";

function Field({ id, label, type = "text", hint, ...rest }) {
  const [show, setShow] = useState(false);
  const isPassword = type === "password";
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold">
        {label}
      </label>
      <div className="relative">
        <input id={id} name={id} type={isPassword && show ? "text" : type} className="field pr-11" {...rest} />
        {isPassword && (
          <button
            type="button"
            onClick={() => setShow((s) => !s)}
            className="absolute right-2 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-md text-ink-muted hover:text-ink"
            aria-label={show ? "Hide password" : "Show password"}
          >
            {show ? <EyeOff size={16} /> : <Eye size={16} />}
          </button>
        )}
      </div>
      {hint && <p className="mt-1.5 text-sm text-ink-faint">{hint}</p>}
    </div>
  );
}

export function AuthForm() {
  const [params, setParams] = useSearchParams();
  const isLogin = params.get("mode") !== "signup";
  const [form, setForm] = useState({ name: "", email: "", password: "", invite: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const setMode = (signup) => {
    setParams(signup ? { mode: "signup" } : {}, { replace: true });
    setError("");
  };

  const onChange = (e) => setForm((f) => ({ ...f, [e.target.name]: e.target.value }));

  const onSubmit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (isLogin) await loginUser(form.email, form.password);
      else await registerUser(form.name, form.email, form.password, form.invite.trim());
      navigate("/dashboard");
    } catch (err) {
      setError(err.message || "Something went wrong. Check the backend is running on port 8000.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="w-full max-w-[400px]">
      <h1 className="display-narrow text-[2rem]">{isLogin ? "Sign in" : "Create your account"}</h1>
      <p className="mt-2 text-ink-muted">
        {isLogin ? "New here? " : "Already have an account? "}
        <button type="button" className="link" onClick={() => setMode(isLogin)}>
          {isLogin ? "Create an account" : "Sign in"}
        </button>
      </p>

      <form onSubmit={onSubmit} className="mt-8 space-y-5" noValidate={false}>
        {!isLogin && (
          <Field id="name" label="Name" value={form.name} onChange={onChange} required minLength={2} autoComplete="name" />
        )}
        <Field id="email" label="Email" type="email" value={form.email} onChange={onChange} required autoComplete="email" />
        <Field
          id="password"
          label="Password"
          type="password"
          value={form.password}
          onChange={onChange}
          required
          minLength={6}
          autoComplete={isLogin ? "current-password" : "new-password"}
          hint={isLogin ? undefined : "At least 6 characters."}
        />
        {!isLogin && (
          <Field
            id="invite"
            label="Invite code (optional)"
            value={form.invite}
            onChange={onChange}
            autoComplete="off"
            hint="Not needed for the first account on a new server, which becomes the admin."
          />
        )}

        {error && (
          <p role="alert" className="rounded-lg border border-danger/40 bg-danger-wash px-3 py-2.5 text-sm text-danger">
            {error}
          </p>
        )}

        <button type="submit" disabled={busy} className="btn btn-primary h-11 w-full">
          {busy ? (isLogin ? "Signing in…" : "Creating account…") : isLogin ? "Sign in" : "Create account"}
        </button>
      </form>
    </div>
  );
}
