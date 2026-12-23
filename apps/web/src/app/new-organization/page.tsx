"use client";

import { useRouter } from "next/navigation";
import type { FormEvent } from "react";
import { Button, Field, Loaded, Problem } from "@/components/ui";
import { api, type Organization, type User, useAction, useApi } from "@/lib/api";

export default function NewOrganization() {
  const router = useRouter();
  const me = useApi<User>("/me");
  const { busy, error, run } = useAction();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = new FormData(event.currentTarget).get("name");
    await run(async () => {
      const created = await api<Organization>("POST", "/organizations", { name });
      router.push(`/o/${created.id}`);
    });
  }

  return (
    <main className="mx-auto max-w-md px-6 py-16">
      <Loaded request={me} what="your account">
        {(user) => (
          <form onSubmit={submit} method="post" className="grid gap-5">
            <h1 className="text-3xl font-bold tracking-tight">Set up your organization</h1>
            <p className="text-muted">
              Your team, their permissions and all work belong to it, {user.display_name}. You will be its
              owner.
            </p>
            <Field label="Organization name" name="name" autoComplete="organization" maxLength={100} />
            <Problem>{error}</Problem>
            <Button type="submit" busy={busy}>
              Create organization
            </Button>
          </form>
        )}
      </Loaded>
    </main>
  );
}
