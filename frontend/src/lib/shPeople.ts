/** StitchHaven: accounts, invite links and sharing charts (ADR 0011). */

import { authRequest } from "./auth";

export interface Account {
  id: string;
  username: string;
  is_admin: boolean;
  disabled: boolean;
  created_at: string;
  last_seen_at: string | null;
  charts: number;
}

export interface Invite {
  id: string;
  note: string | null;
  created_at: string;
  expires_at: string;
}

export interface NewInvite extends Invite {
  token: string;
  path: string;
}

export const fetchAccounts = (): Promise<Account[]> => authRequest("/admin/users");

export const addAccount = (username: string, password: string, isAdmin: boolean): Promise<Account> =>
  authRequest("/admin/users", {
    method: "POST",
    body: JSON.stringify({ username, password, is_admin: isAdmin }),
  });

export const changeAccount = (
  id: string,
  change: { is_admin?: boolean; disabled?: boolean },
): Promise<Account> =>
  authRequest(`/admin/users/${id}`, { method: "PATCH", body: JSON.stringify(change) });

export const resetAccountPassword = (id: string, password: string): Promise<void> =>
  authRequest(`/admin/users/${id}/password`, { method: "POST", body: JSON.stringify({ password }) });

export const removeAccount = (id: string, charts: "keep" | "delete"): Promise<void> =>
  authRequest(`/admin/users/${id}?charts=${charts}`, { method: "DELETE" });

export const fetchInvites = (): Promise<Invite[]> => authRequest("/admin/invites");

export const createInvite = (note: string, days: number): Promise<NewInvite> =>
  authRequest("/admin/invites", {
    method: "POST",
    body: JSON.stringify({ note: note.trim() || null, days }),
  });

export const cancelInvite = (id: string): Promise<void> =>
  authRequest(`/admin/invites/${id}`, { method: "DELETE" });

export const fetchPeople = (): Promise<{ username: string }[]> => authRequest("/people");

export const shareChart = (patternId: string, username: string): Promise<{ pattern_id: string }> =>
  authRequest(`/patterns/${patternId}/share`, {
    method: "POST",
    body: JSON.stringify({ username }),
  });

export function inviteUrl(path: string): string {
  return `${window.location.origin}${path}`;
}
