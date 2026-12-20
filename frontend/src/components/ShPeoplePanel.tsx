/**
 * StitchHaven: Settings → People, for admins (ADR 0011). Add people, make invite links,
 * set a new password, make someone an admin, disable or remove an account.
 */

import { type FormEvent, useCallback, useEffect, useState } from "react";

import { useT } from "../i18n";
import { translateApiError } from "../lib/api";
import { PASSWORD_MIN_LENGTH } from "../lib/auth";
import {
  type Account,
  type Invite,
  type NewInvite,
  addAccount,
  cancelInvite,
  changeAccount,
  createInvite,
  fetchAccounts,
  fetchInvites,
  inviteUrl,
  removeAccount,
  resetAccountPassword,
} from "../lib/shPeople";

const DAY_CHOICES = [1, 7, 30] as const;

export function ShPeoplePanel({ me }: { me: string }) {
  const t = useT();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [people, links] = await Promise.all([fetchAccounts(), fetchInvites()]);
      setAccounts(people);
      setInvites(links);
    } catch (err) {
      setError(translateApiError(t, err));
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setError(null);
    try {
      await action();
      await load();
      return true;
    } catch (err) {
      setError(translateApiError(t, err));
      return false;
    }
  }

  return (
    <section className="panel sh-people" data-testid="sh-people">
      <div>
        <div className="panel-title">{t("sh.people.title")}</div>
        <div className="text-muted" style={{ fontSize: 12 }}>{t("sh.people.intro")}</div>
      </div>
      <ul className="sh-people-list">
        {accounts.map((account) => (
          <li key={account.id} className="sh-person">
            <button
              type="button"
              className="sh-person-row"
              aria-expanded={open === account.id}
              onClick={() => setOpen(open === account.id ? null : account.id)}
            >
              <span className="sh-person-name">{account.username}</span>
              <span className="sh-person-tags">
                {account.username === me && <span className="tag">{t("sh.people.you")}</span>}
                {account.is_admin && <span className="tag tag-accent">{t("sh.people.admin")}</span>}
                {account.disabled && <span className="tag">{t("sh.people.disabled")}</span>}
              </span>
              <span className="text-muted sh-person-meta">
                {t("sh.people.charts", { count: account.charts })}
              </span>
            </button>
            {open === account.id && (
              <PersonActions
                account={account}
                isMe={account.username === me}
                run={run}
                onDone={() => setOpen(null)}
              />
            )}
          </li>
        ))}
      </ul>
      {adding ? (
        <AddPerson run={run} onDone={() => setAdding(false)} />
      ) : (
        <button type="button" className="btn btn-secondary" style={{ minHeight: 44 }}
          onClick={() => setAdding(true)}>
          {t("sh.people.add")}
        </button>
      )}
      <InviteLinks invites={invites} run={run} />
      {error !== null && <p className="auth-error" role="alert">{error}</p>}
    </section>
  );
}

type Run = (action: () => Promise<unknown>) => Promise<boolean>;

function PersonActions({
  account,
  isMe,
  run,
  onDone,
}: {
  account: Account;
  isMe: boolean;
  run: Run;
  onDone: () => void;
}) {
  const t = useT();
  const [password, setPassword] = useState("");
  const [saved, setSaved] = useState(false);
  const [removing, setRemoving] = useState(false);

  async function savePassword(event: FormEvent) {
    event.preventDefault();
    if (await run(() => resetAccountPassword(account.id, password))) {
      setPassword("");
      setSaved(true);
    }
  }

  return (
    <div className="sh-person-actions">
      <form className="sh-inline-form" onSubmit={(e) => void savePassword(e)}>
        <label className="auth-field">
          <span>{t("sh.people.newPassword")}</span>
          <input className="input" type="password" autoComplete="new-password" required
            minLength={PASSWORD_MIN_LENGTH} maxLength={256} value={password}
            onChange={(e) => { setPassword(e.target.value); setSaved(false); }} />
        </label>
        <button type="submit" className="btn btn-secondary" style={{ minHeight: 44 }}>
          {t("sh.people.setPassword")}
        </button>
      </form>
      {saved && <p className="text-muted" role="status">{t("sh.people.passwordSaved")}</p>}
      {!isMe && (
        <div className="sh-button-row">
          <button type="button" className="btn btn-secondary" style={{ minHeight: 44 }}
            onClick={() => void run(() => changeAccount(account.id, { is_admin: !account.is_admin }))}>
            {account.is_admin ? t("sh.people.removeAdmin") : t("sh.people.makeAdmin")}
          </button>
          <button type="button" className="btn btn-secondary" style={{ minHeight: 44 }}
            onClick={() => void run(() => changeAccount(account.id, { disabled: !account.disabled }))}>
            {account.disabled ? t("sh.people.enable") : t("sh.people.disable")}
          </button>
          <button type="button" className="btn btn-secondary" style={{ minHeight: 44 }}
            onClick={() => setRemoving(true)}>
            {t("sh.people.remove")}
          </button>
        </div>
      )}
      {removing && (
        <div className="sh-confirm" role="group" aria-label={t("sh.people.remove")}>
          <p style={{ margin: 0 }}>
            {t("sh.people.removeConfirm", { name: account.username, count: account.charts })}
          </p>
          <button type="button" className="btn btn-primary btn-block" style={{ minHeight: 48 }}
            onClick={() => void run(() => removeAccount(account.id, "keep")).then(onDone)}>
            {t("sh.people.removeKeep")}
          </button>
          <button type="button" className="btn btn-secondary btn-block" style={{ minHeight: 48 }}
            onClick={() => void run(() => removeAccount(account.id, "delete")).then(onDone)}>
            {t("sh.people.removeDelete")}
          </button>
          <button type="button" className="btn btn-ghost btn-block" style={{ minHeight: 44 }}
            onClick={() => setRemoving(false)}>
            {t("library.cancel")}
          </button>
        </div>
      )}
    </div>
  );
}

function AddPerson({ run, onDone }: { run: Run; onDone: () => void }) {
  const t = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [isAdmin, setIsAdmin] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await run(() => addAccount(username.trim(), password, isAdmin))) onDone();
  }

  return (
    <form className="auth-form sh-add-person" onSubmit={(e) => void submit(e)}>
      <label className="auth-field">
        <span>{t("auth.username")}</span>
        <input className="input" autoComplete="off" required maxLength={64}
          pattern="[A-Za-z0-9._\-]+" value={username} onChange={(e) => setUsername(e.target.value)} />
        <small className="text-faint">{t("auth.usernameHint")}</small>
      </label>
      <label className="auth-field">
        <span>{t("sh.people.firstPassword")}</span>
        <input className="input" type="password" autoComplete="new-password" required
          minLength={PASSWORD_MIN_LENGTH} maxLength={256} value={password}
          onChange={(e) => setPassword(e.target.value)} />
        <small className="text-faint">{t("sh.people.firstPasswordHint", { min: PASSWORD_MIN_LENGTH })}</small>
      </label>
      <label className="auth-check">
        <input type="checkbox" checked={isAdmin} onChange={(e) => setIsAdmin(e.target.checked)} />
        <span>{t("sh.people.alsoAdmin")}</span>
      </label>
      <div className="sh-button-row">
        <button type="submit" className="btn btn-primary" style={{ minHeight: 44 }}>
          {t("sh.people.addSubmit")}
        </button>
        <button type="button" className="btn btn-ghost" style={{ minHeight: 44 }} onClick={onDone}>
          {t("library.cancel")}
        </button>
      </div>
    </form>
  );
}

function InviteLinks({ invites, run }: { invites: Invite[]; run: Run }) {
  const t = useT();
  const [note, setNote] = useState("");
  const [days, setDays] = useState<number>(7);
  const [made, setMade] = useState<NewInvite | null>(null);
  const [copied, setCopied] = useState(false);

  async function make(event: FormEvent) {
    event.preventDefault();
    let created: NewInvite | null = null;
    if (await run(async () => { created = await createInvite(note, days); })) {
      setMade(created);
      setNote("");
      setCopied(false);
    }
  }

  const link = made ? inviteUrl(made.path) : "";

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="sh-invites">
      <div className="panel-title" style={{ fontSize: 14 }}>{t("sh.invite.links")}</div>
      <p className="text-muted" style={{ fontSize: 12, margin: 0 }}>{t("sh.invite.linksIntro")}</p>
      <form className="sh-inline-form" onSubmit={(e) => void make(e)}>
        <label className="auth-field">
          <span>{t("sh.invite.note")}</span>
          <input className="input" maxLength={100} value={note} placeholder={t("sh.invite.notePlaceholder")}
            onChange={(e) => setNote(e.target.value)} />
        </label>
        <label className="auth-field">
          <span>{t("sh.invite.validFor")}</span>
          <select className="input" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {DAY_CHOICES.map((choice) => (
              <option key={choice} value={choice}>{t("sh.invite.days", { count: choice })}</option>
            ))}
          </select>
        </label>
        <button type="submit" className="btn btn-secondary" style={{ minHeight: 44 }}>
          {t("sh.invite.make")}
        </button>
      </form>
      {made !== null && (
        <div className="sh-invite-made" data-testid="sh-invite-link">
          <p style={{ margin: 0 }}>{t("sh.invite.madeIntro")}</p>
          <input className="input" readOnly value={link} onFocus={(e) => e.target.select()} />
          <div className="sh-button-row">
            <button type="button" className="btn btn-primary" style={{ minHeight: 44 }}
              onClick={() => void copy()}>
              {copied ? t("sh.invite.copied") : t("sh.invite.copy")}
            </button>
            {typeof navigator.share === "function" && (
              <button type="button" className="btn btn-secondary" style={{ minHeight: 44 }}
                onClick={() => void navigator.share({ title: t("sh.invite.shareTitle"), url: link }).catch(() => {})}>
                {t("sh.invite.share")}
              </button>
            )}
          </div>
          <p className="text-faint" style={{ fontSize: 12, margin: 0 }}>{t("sh.invite.onlyOnce")}</p>
        </div>
      )}
      {invites.length > 0 && (
        <ul className="sh-people-list">
          {invites.map((invite) => (
            <li key={invite.id} className="sh-invite-row">
              <span>{invite.note ?? t("sh.invite.noNote")}</span>
              <span className="text-muted" style={{ fontSize: 12 }}>
                {t("sh.invite.expires", { date: new Date(invite.expires_at).toLocaleDateString() })}
              </span>
              <button type="button" className="btn btn-ghost" style={{ minHeight: 44 }}
                onClick={() => void run(() => cancelInvite(invite.id))}>
                {t("sh.invite.cancel")}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
