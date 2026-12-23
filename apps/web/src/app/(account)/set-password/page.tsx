"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Button, Field, Problem } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { takeTokenFromAddress } from "@/lib/invitation";

export default function SetPassword() {
  const { busy, error, run } = useAction();
  const token = useRef<string>(null);
  const [state, setState] = useState<"loading" | "new" | "existing" | "missing">("loading");

  useEffect(() => {
    token.current ??= takeTokenFromAddress();
    const isNew = new URLSearchParams(window.location.search).has("new");
    setState(token.current ? (isNew ? "new" : "existing") : "missing");
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await run(async () => {
      await api("POST", "/auth/set-password", {
        token: token.current,
        password: form.get("password"),
        display_name: form.get("name") || null,
      });
      window.location.assign("/login?ready");
    });
  }

  if (state === "loading") return null;
  if (state === "missing") {
    return (
      <div className="grid gap-4">
        <h1 className="text-3xl font-bold tracking-tight">This link is incomplete</h1>
        <p>Open the link in your email again, or request a new one.</p>
        <Link className="underline underline-offset-4" href="/forgot-password">
          Request a new link
        </Link>
      </div>
    );
  }
  return (
    <form onSubmit={submit} method="post" className="grid gap-5">
      <h1 className="text-3xl font-bold tracking-tight">
        {state === "new" ? "Finish your account" : "Choose a new password"}
      </h1>
      {state === "new" && (
        <Field
          label="Your name"
          name="name"
          autoComplete="name"
          maxLength={100}
          hint="Your teammates will see this."
        />
      )}
      <Field
        label="Password"
        name="password"
        type="password"
        autoComplete="new-password"
        minLength={12}
        maxLength={128}
        hint="At least 12 characters. A few unrelated words work well."
      />
      <Problem>{error}</Problem>
      <Button type="submit" busy={busy}>
        {state === "new" ? "Create account" : "Save password"}
      </Button>
    </form>
  );
}
