/** StitchHaven: Settings → Account (signed-in name, sign out, sign out everywhere). */

import { useEffect, useState } from "react";

import { useT } from "../i18n";
import { AUTH_CHANGED_EVENT, translateApiError } from "../lib/api";
import { fetchAuthState, signOut, signOutEverywhere } from "../lib/auth";
import { ShApiKeyPanel } from "./ShApiKeyPanel"; // StitchHaven (ADR 0034)
import { ShPeoplePanel } from "./ShPeoplePanel";

export function AccountPanel() {
  const t = useT();
  const [name, setName] = useState<string | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchAuthState(controller.signal)
      .then((state) => {
        setName(state.username);
        setIsAdmin(state.is_admin === true);
      })
      .catch(() => setName(null));
    return () => controller.abort();
  }, []);

  async function run(action: () => Promise<void>) {
    setError(null);
    try {
      await action();
      window.dispatchEvent(new Event(AUTH_CHANGED_EVENT));
    } catch (err) {
      setError(translateApiError(t, err));
    }
  }

  return (
    <>
    <section className="panel">
      <div>
        <div className="panel-title">{t("auth.section")}</div>
        {name !== null && (
          <div className="text-muted" style={{ fontSize: 12 }}>
            {t("auth.signedInAs", { name })}
          </div>
        )}
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="btn btn-secondary" style={{ minHeight: 44 }}
          onClick={() => void run(signOut)}>
          {t("auth.signOut")}
        </button>
        <button type="button" className="btn btn-secondary" style={{ minHeight: 44 }}
          onClick={() => void run(signOutEverywhere)}>
          {t("auth.signOutEverywhere")}
        </button>
      </div>
      {error !== null && <p className="auth-error" role="alert">{error}</p>}
    </section>
    {/* StitchHaven (ADR 0034): your own key for AI agents and scripts. */}
    {name !== null && <ShApiKeyPanel />}
    {/* StitchHaven (ADR 0011): admins manage accounts and invite links. */}
    {isAdmin && name !== null && <ShPeoplePanel me={name} />}
    </>
  );
}
