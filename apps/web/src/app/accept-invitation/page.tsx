"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, Problem } from "@/components/ui";
import { type ApiError, api, type Organization, type User, useAction } from "@/lib/api";
import { pendingInvitation, takeTokenFromAddress } from "@/lib/invitation";

type State = "loading" | "missing" | "signed-out" | "offline" | User;

export default function AcceptInvitation() {
  const { busy, error, run } = useAction();
  const [state, setState] = useState<State>("loading");

  useEffect(() => {
    const token = takeTokenFromAddress();
    if (token) pendingInvitation.set(token);
    if (!pendingInvitation.get()) return setState("missing");
    api<User>("GET", "/me").then(setState, (e: ApiError) =>
      setState(e.status === 401 ? "signed-out" : "offline"),
    );
  }, []);

  const join = () =>
    run(async () => {
      const token = pendingInvitation.get();
      const organization = await api<Organization>("POST", "/invitations/accept", { token });
      pendingInvitation.clear();
      window.location.assign(`/o/${organization.id}`);
    });

  const signOut = () =>
    run(async () => {
      await api("POST", "/auth/logout");
      setState("signed-out");
    });

  return (
    <main className="mx-auto grid max-w-md gap-5 px-6 py-16">
      <h1 className="text-3xl font-bold tracking-tight">You have been invited</h1>
      {state === "loading" && <p role="status">Checking your invitation…</p>}
      {state === "missing" && <p>This link is incomplete. Open the link in your email again.</p>}
      {state === "offline" && <Problem>Could not reach the server. Reload the page to try again.</Problem>}
      {state === "signed-out" && (
        <>
          <p>
            Sign in with the email address that was invited. If you are new, create an account with that
            address.
          </p>
          <Link
            className="rounded-md bg-action px-4 py-2.5 text-center font-semibold text-white"
            href="/login"
          >
            Sign in
          </Link>
          <Link className="text-center underline underline-offset-4" href="/register">
            Create an account
          </Link>
        </>
      )}
      {typeof state === "object" && (
        <>
          <p className="[overflow-wrap:anywhere]">
            You are signed in as <strong>{state.email}</strong>.
          </p>
          <Problem>{error}</Problem>
          <Button busy={busy} onClick={join}>
            Join organization
          </Button>
          <Button look="quiet" disabled={busy} onClick={signOut}>
            Use a different account
          </Button>
          <button
            type="button"
            className="min-h-11 underline underline-offset-4"
            onClick={() => {
              pendingInvitation.clear();
              window.location.assign("/");
            }}
          >
            Ignore this invitation
          </button>
        </>
      )}
    </main>
  );
}
