"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { Button, Field, Problem } from "@/components/ui";
import { api, safePath, useAction } from "@/lib/api";
import { pendingInvitation } from "@/lib/invitation";

export default function Login() {
  const { busy, error, run } = useAction();
  const [note, setNote] = useState("");

  useEffect(() => {
    if (new URLSearchParams(window.location.search).has("ready"))
      setNote("Your password is set. Sign in to continue.");
    else if (pendingInvitation.get()) setNote("Sign in with the email address that was invited.");
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await run(async () => {
      await api("POST", "/auth/login", { email: form.get("email"), password: form.get("password") });
      const next = new URLSearchParams(window.location.search).get("next");
      // A full page load, so nothing from a previous session stays in memory.
      window.location.assign(pendingInvitation.get() ? "/accept-invitation" : safePath(next));
    });
  }

  return (
    <form onSubmit={submit} method="post" className="grid gap-5">
      <h1 className="text-3xl font-bold tracking-tight">Sign in</h1>
      {note && <p role="status">{note}</p>}
      <Field label="Email" name="email" type="email" autoComplete="username" />
      <Field label="Password" name="password" type="password" autoComplete="current-password" />
      <Problem>{error}</Problem>
      <Button type="submit" busy={busy}>
        Sign in
      </Button>
      <p className="flex flex-wrap justify-between gap-3">
        <Link className="underline underline-offset-4" href="/register">
          Create an account
        </Link>
        <Link className="underline underline-offset-4" href="/forgot-password">
          Forgot password?
        </Link>
      </p>
    </form>
  );
}
