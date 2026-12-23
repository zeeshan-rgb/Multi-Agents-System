"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useState } from "react";
import { api, useAction } from "@/lib/api";
import { Button, Field, Problem } from "./ui";

/** Registration and password recovery are the same step: ask for an address, then email a link. */
export function EmailLinkForm({
  title,
  intro,
  action,
  endpoint,
  sent,
}: {
  title: string;
  intro: string;
  action: string;
  endpoint: string;
  sent: ReactNode;
}) {
  const { busy, error, run } = useAction();
  const [address, setAddress] = useState<string>();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email"));
    if (await run(() => api("POST", endpoint, { email }))) setAddress(email);
  }

  if (address) {
    return (
      <div role="status" className="grid gap-4">
        <h1 className="text-3xl font-bold tracking-tight">Check your email</h1>
        <p className="[overflow-wrap:anywhere]">
          {sent} <strong>{address}</strong>. The link works once, for one hour.
        </p>
        <p className="text-muted">Nothing there? Check your spam folder, or go back and try again.</p>
        <Button look="quiet" onClick={() => setAddress(undefined)}>
          Use a different address
        </Button>
      </div>
    );
  }
  return (
    <form onSubmit={submit} method="post" className="grid gap-5">
      <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
      <p className="text-muted">{intro}</p>
      <Field label="Email" name="email" type="email" autoComplete="email" />
      <Problem>{error}</Problem>
      <Button type="submit" busy={busy}>
        {action}
      </Button>
      <Link className="underline underline-offset-4" href="/login">
        Back to sign in
      </Link>
    </form>
  );
}
