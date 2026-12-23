"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";
import { Button, Problem } from "@/components/ui";
import { api, type Organization, type OrganizationDetail, type User, useAction, useApi } from "@/lib/api";
import { OrganizationContext } from "@/lib/organization";

// Only sections that work. A new section is added here when its feature exists.
const SECTIONS = [
  { path: "", name: "Overview", needs: "org.view" },
  { path: "/members", name: "Members", needs: "members.view" },
  { path: "/workspaces", name: "Workspaces", needs: "org.view" },
  { path: "/ai", name: "AI", needs: "integrations.manage" },
  { path: "/activity", name: "Activity", needs: "audit.view" },
  { path: "/settings", name: "Settings", needs: "org.view" },
];

export default function OrganizationLayout({ children }: { children: ReactNode }) {
  const { orgId } = useParams<{ orgId: string }>();
  const pathname = usePathname();
  const router = useRouter();
  const base = `/o/${orgId}`;
  const detail = useApi<OrganizationDetail>(`/organizations/${encodeURIComponent(orgId)}`);
  const all = useApi<Organization[]>("/organizations");
  const me = useApi<User>("/me");
  const { busy, error, run } = useAction();

  useEffect(() => {
    if (detail.data) window.localStorage.setItem("last-organization", detail.data.id);
  }, [detail.data]);

  if (detail.error) {
    const missing = detail.error.status === 404 || detail.error.status === 422;
    return (
      <main className="mx-auto grid max-w-md justify-items-start gap-4 px-6 py-16">
        <h1 className="text-3xl font-bold tracking-tight">
          {missing ? "Organization not found" : "Could not open the organization"}
        </h1>
        <p>{missing ? "It may not exist, or you may no longer be a member." : detail.error.message}</p>
        {missing ? (
          <Link className="underline underline-offset-4" href="/">
            Go to your organizations
          </Link>
        ) : (
          <Button onClick={detail.reload}>Try again</Button>
        )}
      </main>
    );
  }
  if (!detail.data || !me.data) {
    return (
      <main className="p-8">
        {me.error ? <Problem>{me.error.message}</Problem> : <p role="status">Opening your organization…</p>}
      </main>
    );
  }

  const organization = detail.data;
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16rem_1fr]">
      <a
        href="#content"
        className="absolute left-3 z-10 -translate-y-full rounded-b-md bg-white px-4 py-2 focus:translate-y-0"
      >
        Skip to content
      </a>
      <div className="on-dark flex flex-col gap-4 bg-petrol p-4 text-white lg:sticky lg:top-0 lg:h-dvh lg:gap-8 lg:p-5">
        <div className="grid gap-1.5">
          <label htmlFor="organization" className="text-sm text-white/75">
            Organization
          </label>
          <select
            id="organization"
            value={organization.id}
            onChange={(e) =>
              router.push(e.target.value === "new" ? "/new-organization" : `/o/${e.target.value}`)
            }
            className="min-h-11 w-full rounded-md border border-white/40 bg-petrol px-2 font-bold"
          >
            {(all.data ?? [organization]).map((o) => (
              <option key={o.id} value={o.id}>
                {o.id === organization.id ? organization.name : o.name}
              </option>
            ))}
            <option value="new">Create another…</option>
          </select>
        </div>
        <nav aria-label="Main" className="-mx-1 flex gap-1 overflow-x-auto p-1 lg:grid lg:overflow-visible">
          {SECTIONS.filter((s) => organization.permissions.includes(s.needs)).map((s) => {
            const here = pathname === base + s.path;
            return (
              <Link
                key={s.path}
                href={base + s.path}
                aria-current={here ? "page" : undefined}
                className={`flex min-h-11 items-center rounded-md px-3 whitespace-nowrap ${
                  here ? "bg-white font-bold text-petrol" : "text-white/85 hover:bg-white/10"
                }`}
              >
                {s.name}
              </Link>
            );
          })}
        </nav>
        <div className="flex items-center justify-between gap-3 lg:mt-auto lg:grid">
          <div className="min-w-0">
            <p className="truncate font-semibold">{me.data.display_name}</p>
            <p className="truncate text-sm text-white/75">{me.data.email}</p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api("POST", "/auth/logout");
                window.location.assign("/login");
              })
            }
            className="min-h-11 shrink-0 rounded-md px-3 ring-1 ring-white/40 hover:bg-white/10"
          >
            Sign out
          </button>
          {error && <p role="alert">{error}</p>}
        </div>
      </div>
      <main id="content" className="min-w-0 px-5 py-8 lg:px-12 lg:py-12">
        <div className="mx-auto max-w-4xl">
          <OrganizationContext value={{ organization, me: me.data, reload: detail.reload }}>
            {children}
          </OrganizationContext>
        </div>
      </main>
    </div>
  );
}
