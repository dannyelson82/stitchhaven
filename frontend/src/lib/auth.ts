/**
 * StitchHaven: first-run setup and login (ADR 0002, 0005). Talks to `/api/auth/*`
 * and `/api/setup`; the session itself is an HttpOnly cookie the page never sees.
 */

import { ApiError, apiFetch } from "./api";

export interface AuthState {
  setup_required: boolean;
  authenticated: boolean;
  username: string | null;
  method: "session" | "api_key" | null;
  csrf_token: string;
  /** Admins see Settings → People (ADR 0011). */
  is_admin?: boolean;
}

export async function authRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(`/api${path}`, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json" },
  });
  if (!response.ok) {
    let code = "unknown";
    let params: Record<string, string | number> = {};
    try {
      const body = (await response.json()) as { detail?: { code?: string; params?: typeof params } };
      if (typeof body.detail?.code === "string") {
        code = body.detail.code;
        params = body.detail.params ?? {};
      } else if (response.status === 422) {
        code = "validation_failed";
      }
    } catch {
      // not JSON: keep "unknown"
    }
    throw new ApiError(response.status, code, params);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function fetchAuthState(signal?: AbortSignal): Promise<AuthState> {
  return authRequest<AuthState>("/auth/state", signal ? { signal } : {});
}

export function createAdmin(username: string, password: string): Promise<AuthState> {
  return authRequest<AuthState>("/setup", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function signIn(username: string, password: string, remember: boolean): Promise<AuthState> {
  return authRequest<AuthState>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password, remember }),
  });
}

export function signOut(): Promise<void> {
  return authRequest<void>("/auth/logout", { method: "POST" });
}

export function signOutEverywhere(): Promise<void> {
  return authRequest<void>("/auth/logout-all", { method: "POST" });
}

export function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  return authRequest<void>("/auth/password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
}

export const PASSWORD_MIN_LENGTH = 10;

// --- invite links (ADR 0011) -------------------------------------------------------

export interface InviteCheck {
  valid: boolean;
  expires_at?: string | null;
}

export function checkInvite(token: string): Promise<InviteCheck> {
  return authRequest<InviteCheck>(`/invites/${encodeURIComponent(token)}`);
}

export function acceptInvite(token: string, username: string, password: string): Promise<AuthState> {
  return authRequest<AuthState>(`/invites/${encodeURIComponent(token)}/accept`, {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

/** The invite token when the page was opened from an invite link (`/invite/<token>`). */
export function inviteTokenFromLocation(): string | null {
  const match = /^\/invite\/([A-Za-z0-9_-]{16,128})\/?$/.exec(window.location.pathname);
  return match ? match[1]! : null;
}
