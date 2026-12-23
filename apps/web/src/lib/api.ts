"use client";

import { useCallback, useEffect, useState } from "react";

export type Role = "owner" | "admin" | "manager" | "developer" | "analyst" | "viewer";
export type User = { id: string; email: string; display_name: string };
export type Organization = { id: string; name: string; slug: string; role: Role };
export type OrganizationDetail = Organization & { permissions: string[] };
export type Workspace = { id: string; name: string; created_at: string };
export type Member = { id: string; user_id: string; email: string; display_name: string; role: Role };
export type Invitation = { id: string; email: string; role: Role; expires_at: string };
export type AuditEntry = {
  id: number;
  actor_id: string | null;
  action: string;
  target_kind: string;
  target_id: string | null;
  details: Record<string, string>;
  created_at: string;
};

export type Provider = {
  code: string;
  name: string;
  key: {
    hint: string;
    health: "untested" | "healthy" | "failing" | "revoked";
    last_checked_at: string | null;
  } | null;
};
// Money and token prices arrive as text, because they are exact decimal numbers.
export type AiModel = {
  ref: string;
  provider: string;
  name: string;
  input_usd_per_mtok: string;
  output_usd_per_mtok: string;
  long_prompt_tokens: number | null;
  approved: boolean;
};
export type AiSetup = { providers: Provider[]; models: AiModel[] };
export type Period = "run" | "day" | "month";
export type Limit = {
  workspace_id: string | null;
  period: Period;
  limit_usd: string;
  spent_usd: string | null;
};
export type Trial = {
  text: string;
  model: string;
  refused: boolean;
  truncated: boolean;
  input_tokens: number;
  output_tokens: number;
  cost_usd: string;
  latency_ms: number;
};
export type Usage = {
  month_usd: string;
  by_model: {
    model: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: string;
  }[];
  recent: {
    id: string;
    created_at: string;
    model: string;
    workspace: string;
    fallback_from: string | null;
    attempt: number;
    outcome: "ok" | "refused" | "rate_limited" | "error" | "timeout" | "unknown";
    cost_usd: string;
    cost_is_estimate: boolean;
    latency_ms: number;
  }[];
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

function messageFrom(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.message) return `Check what you entered: ${detail[0].message}`;
  if (status >= 500) return "The server could not complete this. Nothing was changed. Try again in a moment.";
  return "This did not work. Check what you entered and try again.";
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Could not reach the server. Check your connection and try again.");
  }
  const text = await response.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    // Not JSON, for example an error page from a proxy. The status still tells us what happened.
  }
  if (!response.ok) throw new ApiError(response.status, messageFrom(response.status, parsed));
  return parsed as T;
}

/** Sends people to sign in, and back to where they were afterwards. */
export function goToLogin() {
  const here = window.location.pathname;
  window.location.assign(here === "/" ? "/login" : `/login?next=${encodeURIComponent(here)}`);
}

/** Only paths on this site, so a crafted link cannot send someone elsewhere after sign-in. */
export function safePath(next: string | null): string {
  if (!next) return "/";
  try {
    const url = new URL(next, window.location.origin);
    return next.startsWith("/") && url.origin === window.location.origin ? url.pathname : "/";
  } catch {
    return "/";
  }
}

export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: ApiError }>({ path: null });
  const [version, setVersion] = useState(0);

  // biome-ignore lint/correctness/useExhaustiveDependencies: version is how reload() asks for a new request
  useEffect(() => {
    if (!path) return;
    let current = true;
    api<T>("GET", path).then(
      (data) => current && setState({ path, data }),
      (error: ApiError) => {
        if (!current) return;
        if (error.status === 401) goToLogin();
        else setState({ path, error });
      },
    );
    return () => {
      current = false;
    };
  }, [path, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const fresh = state.path === path; // never show one organization's data under another's address
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : undefined, reload };
}

/** Runs one change at a time and keeps its error message. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const run = useCallback(async (action: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && !window.location.pathname.startsWith("/login")) {
        goToLogin();
      } else {
        setError(e instanceof Error ? e.message : "Something went wrong. Try again.");
      }
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, clear: useCallback(() => setError(undefined), []) };
}
