import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import QRCode from "qrcode";
import { api } from "../lib/api";
import { useAuth, type Me } from "../lib/auth";
import { phone } from "../lib/phone";
import { Field, Modal, Notice, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { useTheme } from "../lib/theme";
import { Logo, Wordmark } from "../components/Brand";

function ThemeToggle() {
  const { dark, toggle } = useTheme();
  return (
    <button type="button" onClick={toggle} aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      title={dark ? "Light mode" : "Dark mode"}
      className="inline-flex h-9 w-9 items-center justify-center rounded-md text-[#c9ddd1] hover:bg-white/10 hover:text-white">
      <Icon name={dark ? "sun" : "moon"} />
    </button>
  );
}

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="blueprint relative flex min-h-screen flex-col items-center justify-center gap-4 bg-night p-4">
      <div className="absolute right-4 top-4"><ThemeToggle /></div>
      <div className="card w-full max-w-md overflow-hidden">
        <div className="sun-bar h-1" />
        <div className="border-b border-slate-100 px-6 py-5">
          <div className="flex items-center gap-3">
            <Logo className="h-12 w-12" />
            <div>
              <h1 className="m-0"><Wordmark className="text-[26px]" /><span className="sr-only"> sign-in</span></h1>
              <div className="text-xs text-slate-500">{title}</div>
            </div>
          </div>
        </div>
        <div className="space-y-4 px-6 py-5">{children}</div>
      </div>
    </div>
  );
}

/** In the Android app, whoever can unlock the phone may set a new password. On a computer, zeroklip-cli does this. */
function Forgotten({ email: known, onClose }: { email: string; onClose: () => void }) {
  const toast = useToast();
  const [email, setEmail] = useState(known);
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password !== repeat) return setError("The two passwords are not the same.");
    try {
      const answer = await phone!.ask<{ done: boolean; error: string | null }>("forgotten", email.trim(), password);
      if (answer.error) return setError(answer.error);
      if (answer.done) { toast.success("Your password was changed. Sign in with the new one."); onClose(); }
    } catch (e) { setError((e as Error).message); }
  }
  return (
    <Modal title="A new password" open onClose={onClose}>
      <form className="space-y-4" onSubmit={submit}>
        <p className="text-sm">ZeroKlip asks for the screen lock of this phone first.</p>
        {error && <Notice kind="danger">{error}</Notice>}
        <Field label="Email"><input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
        <Field label="New password" help="At least 12 characters, with upper case, lower case, digits and symbols, or 20 or more characters.">
          <input className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        <Field label="Repeat it"><input className="input" type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} required /></Field>
        <button className="btn-primary w-full">Change the password</button>
      </form>
    </Modal>
  );
}

export function Login() {
  const { setMe } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [forgotten, setForgotten] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      setMe(await api.post<Me>("/auth/login", { email, password }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Shell title="Sign in">
      <form className="space-y-4" onSubmit={submit}>
        {error && <Notice kind="danger">{error}</Notice>}
        <Field label="Email"><input className="input" type="email" autoComplete="username" value={email}
          onChange={(e) => setEmail(e.target.value)} required autoFocus /></Field>
        <Field label="Password"><input className="input" type="password" autoComplete="current-password" value={password}
          onChange={(e) => setPassword(e.target.value)} required /></Field>
        <button className="btn-primary w-full" disabled={busy}>{busy ? "Signing in..." : "Sign in"}</button>
        <p className="text-xs text-slate-500">After five wrong passwords the account is locked for 15 minutes. {phone
          ? <button type="button" className="link underline" onClick={() => setForgotten(true)}>Forgotten your password?</button>
          : "Forgotten your password? Ask an administrator to reset it."}</p>
      </form>
      {forgotten && <Forgotten email={email} onClose={() => setForgotten(false)} />}
    </Shell>
  );
}

export function MfaVerify() {
  const { setMe, logout } = useAuth();
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      setMe(await api.post<Me>("/auth/mfa/verify", { code }));
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <Shell title="Two-step verification">
      <form className="space-y-4" onSubmit={submit}>
        {error && <Notice kind="danger">{error}</Notice>}
        <Field label="6-digit code from your authenticator app">
          <input className="input text-center text-lg tracking-widest" inputMode="numeric" autoComplete="one-time-code"
            maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus />
        </Field>
        <button className="btn-primary w-full" disabled={code.length !== 6}>Verify</button>
        <button type="button" className="btn-ghost w-full" onClick={logout}>Cancel</button>
      </form>
    </Shell>
  );
}

export function PasswordForm({ onDone, intro }: { onDone?: () => void; intro?: ReactNode }) {
  const { setMe } = useAuth();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (next !== repeat) return setError("The new passwords do not match");
    try {
      setMe(await api.post<Me>("/auth/change-password", { current_password: current, new_password: next }));
      toast.success("Password changed. Other sessions were signed out.");
      setCurrent(""); setNext(""); setRepeat(""); setError("");
      onDone?.();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <form className="space-y-3" onSubmit={submit}>
      {intro}
      {error && <Notice kind="danger">{error}</Notice>}
      <Field label="Current password"><input className="input" type="password" autoComplete="current-password"
        value={current} onChange={(e) => setCurrent(e.target.value)} required /></Field>
      <Field label="New password" help="At least 12 characters; mix upper case, lower case, digits and symbols (or use 20+ characters).">
        <input className="input" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required />
      </Field>
      <Field label="Repeat the new password"><input className="input" type="password" autoComplete="new-password"
        value={repeat} onChange={(e) => setRepeat(e.target.value)} required /></Field>
      <button className="btn-primary">Change password</button>
    </form>
  );
}

export function ForcePasswordChange() {
  const { logout } = useAuth();
  return (
    <Shell title="Choose a new password">
      <PasswordForm intro={<Notice kind="warning">You signed in with a temporary password. Choose your own before continuing.</Notice>} />
      <button type="button" className="btn-ghost w-full" onClick={logout}>Sign out</button>
    </Shell>
  );
}

export function MfaSetup({ embedded = false }: { embedded?: boolean }) {
  const { me, setMe, logout } = useAuth();
  const toast = useToast();
  const [secret, setSecret] = useState<{ secret: string; uri: string } | null>(null);
  const [qr, setQr] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  useEffect(() => {
    if (secret) QRCode.toDataURL(secret.uri, { margin: 1, width: 200 }).then(setQr);
  }, [secret]);
  const body = me?.mfa_enabled ? (
    <div className="space-y-3">
      <Notice kind="success">Two-step verification is on for your account.</Notice>
      <Field label="Password (to turn MFA off)"><input className="input" type="password" value={password}
        onChange={(e) => setPassword(e.target.value)} /></Field>
      <button className="btn-secondary" onClick={async () => {
        try { setMe(await api.post<Me>("/auth/mfa/disable", { password })); toast.success("MFA turned off"); }
        catch (e) { toast.error(e); }
      }}>Turn off MFA</button>
    </div>
  ) : (
    <div className="space-y-3 text-sm">
      {me?.mfa_setup_required && <Notice kind="warning">Your company requires two-step verification. Set it up to continue.</Notice>}
      <p>Use an authenticator app (Microsoft Authenticator, Google Authenticator, 1Password...).</p>
      {!secret ? <button className="btn-primary" onClick={async () => {
        try { setSecret(await api.post("/auth/mfa/setup")); } catch (e) { toast.error(e); }
      }}>Start set-up</button> : (
        <>
          {qr && <img src={qr} alt="QR code for your authenticator app" className="h-48 w-48 rounded border" />}
          <div className="text-xs text-slate-500">Or enter this key by hand: <code className="select-all break-all">{secret.secret}</code></div>
          <Field label="Code shown by the app"><input className="input w-40 text-center tracking-widest" inputMode="numeric"
            maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} /></Field>
          <button className="btn-primary" disabled={code.length !== 6} onClick={async () => {
            try { setMe(await api.post<Me>("/auth/mfa/enable", { code })); toast.success("MFA is on"); }
            catch (e) { toast.error(e); }
          }}>Turn on MFA</button>
        </>
      )}
    </div>
  );
  if (embedded) return body;
  return <Shell title="Set up two-step verification">{body}<button type="button" className="btn-ghost w-full" onClick={logout}>Sign out</button></Shell>;
}
