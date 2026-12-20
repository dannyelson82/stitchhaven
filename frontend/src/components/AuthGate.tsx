/**
 * StitchHaven: shows first-run setup, the sign-in page or the app (ADR 0002, 0005).
 *
 * Offline-first: if the server can't be reached at all, the app opens anyway and
 * works from the IndexedDB cache; marks sync once the server is back and the login
 * is still valid. A 401 from any API call (`AUTH_CHANGED_EVENT`) re-checks the state.
 */

import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";

import { useT } from "../i18n";
import { AUTH_CHANGED_EVENT, translateApiError } from "../lib/api";
import {
  type AuthState,
  PASSWORD_MIN_LENGTH,
  acceptInvite,
  checkInvite,
  createAdmin,
  fetchAuthState,
  inviteTokenFromLocation,
  signIn,
} from "../lib/auth";

type GateState =
  | { kind: "checking" }
  | { kind: "offline" }
  | { kind: "ready"; auth: AuthState };

export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<GateState>({ kind: "checking" });

  const check = useCallback(async () => {
    try {
      setState({ kind: "ready", auth: await fetchAuthState() });
    } catch {
      setState({ kind: "offline" });
    }
  }, []);

  useEffect(() => {
    void check();
    const onChange = () => void check();
    window.addEventListener(AUTH_CHANGED_EVENT, onChange);
    return () => window.removeEventListener(AUTH_CHANGED_EVENT, onChange);
  }, [check]);

  if (state.kind === "checking") return null;
  if (state.kind === "offline") return <>{children}</>;
  if (state.auth.setup_required) return <SetupScreen onDone={check} />;
  // StitchHaven (ADR 0011): an invite link opens the "create your account" page.
  const invite = inviteTokenFromLocation();
  if (invite !== null && !state.auth.authenticated) {
    return <InviteScreen token={invite} onDone={leaveInvite(check)} />;
  }
  if (invite !== null) window.history.replaceState(null, "", "/");
  if (!state.auth.authenticated) return <SignInScreen onDone={check} />;
  return <>{children}</>;
}

function AuthCard({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  const t = useT();
  return (
    <main className="auth-page">
      <div className="card auth-card elev-md">
        <p className="auth-brand">{t("app.name")}</p>
        <h1 className="auth-title">{title}</h1>
        <p className="text-muted">{intro}</p>
        {children}
      </div>
    </main>
  );
}

function SetupScreen({ onDone }: { onDone: () => void }) {
  const t = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password !== repeat) {
      setError(t("auth.passwordsDiffer"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createAdmin(username.trim(), password);
      onDone();
    } catch (err) {
      setError(translateApiError(t, err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title={t("auth.setup.title")} intro={t("auth.setup.intro")}>
      <form className="auth-form" onSubmit={(e) => void submit(e)}>
        <label className="auth-field">
          <span>{t("auth.username")}</span>
          <input className="input" autoComplete="username" required maxLength={64}
            pattern="[A-Za-z0-9._\-]+" value={username} onChange={(e) => setUsername(e.target.value)} />
          <small className="text-faint">{t("auth.usernameHint")}</small>
        </label>
        <label className="auth-field">
          <span>{t("auth.password")}</span>
          <input className="input" type="password" autoComplete="new-password" required
            minLength={PASSWORD_MIN_LENGTH} maxLength={256} value={password}
            onChange={(e) => setPassword(e.target.value)} />
          <small className="text-faint">{t("auth.passwordHint", { min: PASSWORD_MIN_LENGTH })}</small>
        </label>
        <label className="auth-field">
          <span>{t("auth.passwordRepeat")}</span>
          <input className="input" type="password" autoComplete="new-password" required
            minLength={PASSWORD_MIN_LENGTH} maxLength={256} value={repeat}
            onChange={(e) => setRepeat(e.target.value)} />
        </label>
        {error !== null && <p className="auth-error" role="alert">{error}</p>}
        <button className="btn btn-primary btn-block" type="submit" disabled={busy}>
          {t("auth.setup.submit")}
        </button>
      </form>
    </AuthCard>
  );
}

function SignInScreen({ onDone }: { onDone: () => void }) {
  const t = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(username.trim(), password, remember);
      onDone();
    } catch (err) {
      setError(translateApiError(t, err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title={t("auth.signIn.title")} intro={t("auth.signIn.intro")}>
      <form className="auth-form" onSubmit={(e) => void submit(e)}>
        <label className="auth-field">
          <span>{t("auth.username")}</span>
          <input className="input" autoComplete="username" required maxLength={64}
            value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="auth-field">
          <span>{t("auth.password")}</span>
          <input className="input" type="password" autoComplete="current-password" required
            maxLength={256} value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <label className="auth-check">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          <span>{t("auth.remember")}</span>
        </label>
        {error !== null && <p className="auth-error" role="alert">{error}</p>}
        <button className="btn btn-primary btn-block" type="submit" disabled={busy}>
          {t("auth.signIn.submit")}
        </button>
      </form>
    </AuthCard>
  );
}

function leaveInvite(check: () => Promise<void>): () => void {
  return () => {
    window.history.replaceState(null, "", "/");
    void check();
  };
}

/** StitchHaven (ADR 0011): someone opened an invite link and picks a name and password. */
function InviteScreen({ token, onDone }: { token: string; onDone: () => void }) {
  const t = useT();
  const [valid, setValid] = useState<boolean | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    checkInvite(token)
      .then((result) => setValid(result.valid))
      .catch(() => setValid(false));
  }, [token]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password !== repeat) {
      setError(t("auth.passwordsDiffer"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await acceptInvite(token, username.trim(), password);
      onDone();
    } catch (err) {
      setError(translateApiError(t, err));
    } finally {
      setBusy(false);
    }
  }

  if (valid === null) return null;
  if (!valid) {
    return (
      <AuthCard title={t("sh.invite.invalidTitle")} intro={t("sh.invite.invalidIntro")}>
        <button className="btn btn-primary btn-block" type="button" onClick={onDone}>
          {t("sh.invite.toSignIn")}
        </button>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={t("sh.invite.title")} intro={t("sh.invite.intro")}>
      <form className="auth-form" onSubmit={(e) => void submit(e)}>
        <label className="auth-field">
          <span>{t("auth.username")}</span>
          <input className="input" autoComplete="username" required maxLength={64}
            pattern="[A-Za-z0-9._\-]+" value={username} onChange={(e) => setUsername(e.target.value)} />
          <small className="text-faint">{t("auth.usernameHint")}</small>
        </label>
        <label className="auth-field">
          <span>{t("auth.password")}</span>
          <input className="input" type="password" autoComplete="new-password" required
            minLength={PASSWORD_MIN_LENGTH} maxLength={256} value={password}
            onChange={(e) => setPassword(e.target.value)} />
          <small className="text-faint">{t("auth.passwordHint", { min: PASSWORD_MIN_LENGTH })}</small>
        </label>
        <label className="auth-field">
          <span>{t("auth.passwordRepeat")}</span>
          <input className="input" type="password" autoComplete="new-password" required
            minLength={PASSWORD_MIN_LENGTH} maxLength={256} value={repeat}
            onChange={(e) => setRepeat(e.target.value)} />
        </label>
        {error !== null && <p className="auth-error" role="alert">{error}</p>}
        <button className="btn btn-primary btn-block" type="submit" disabled={busy}>
          {t("sh.invite.submit")}
        </button>
      </form>
    </AuthCard>
  );
}
