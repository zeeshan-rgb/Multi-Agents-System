"use client";

import { useState } from "react";
import { Button, Loaded, PageHeader, Problem } from "@/components/ui";
import { money, providerName } from "@/lib/ai";
import { type AuditEntry, api, type Member, type Role, useAction, useApi } from "@/lib/api";
import { useOrganization } from "@/lib/organization";
import { ROLES } from "@/lib/roles";

const PAGE = 50;

const role = (value?: string) => ROLES[value as Role]?.name ?? value ?? "";

const names = (value: unknown) => (Array.isArray(value) ? value.join(", ") : "");

function describe(entry: AuditEntry, person: (id?: string | null) => string): string {
  const d = entry.details;
  switch (entry.action) {
    case "organization.created":
      return `created the organization ${d.name}`;
    case "organization.renamed":
      return `renamed the organization to ${d.name}`;
    case "workspace.created":
      return `added the workspace ${d.name}`;
    case "workspace.renamed":
      return `renamed a workspace to ${d.name}`;
    case "workspace.deleted":
      return "deleted a workspace";
    case "invitation.created":
      return `invited ${d.email} as ${role(d.role)}`;
    case "invitation.revoked":
      return `cancelled the invitation for ${d.email}`;
    case "invitation.accepted":
      return `joined as ${role(d.role)}`;
    case "member.role_changed":
      return `changed ${person(d.user_id)} from ${role(d.old)} to ${role(d.new)}`;
    case "member.removed":
      return `removed ${person(d.user_id)}`;
    case "member.left":
      return "left the organization";
    case "ai_key.added":
      return `added a key for ${providerName(d.provider)}`;
    case "ai_key.replaced":
      return `replaced the key for ${providerName(d.provider)}`;
    case "ai_key.removed":
      return `removed the key for ${providerName(d.provider)}`;
    case "ai_models.changed":
      return [
        d.added?.length ? `approved ${names(d.added)}` : "",
        d.removed?.length ? `withdrew approval for ${names(d.removed)}` : "",
      ]
        .filter(Boolean)
        .join(" and ");
    case "ai_limit.changed": {
      const limit = `the AI spending limit per ${d.period} for ${entry.target_kind === "workspace" ? "a workspace" : "the organization"}`;
      return d.limit_usd == null ? `removed ${limit}` : `set ${limit} to ${money(d.limit_usd)}`;
    }
    default:
      return entry.action; // a new kind of event is shown as it is, never hidden
  }
}

export default function Activity() {
  const { path } = useOrganization();
  const first = useApi<AuditEntry[]>(`${path}/audit-log?size=${PAGE}`);
  const members = useApi<Member[]>(`${path}/members`);
  const [older, setOlder] = useState<AuditEntry[]>([]);
  const [finished, setFinished] = useState(false);
  const more = useAction();
  const person = (id?: string | null) =>
    members.data?.find((m) => m.user_id === id)?.display_name ?? "a former member";

  return (
    <>
      <PageHeader title="Activity">
        Every change to people, workspaces and settings. Entries cannot be edited or deleted.
      </PageHeader>
      <Loaded request={members} what="members">
        {() => (
          <Loaded request={first} what="activity">
            {(newest) => {
              const entries = [...newest, ...older];
              return (
                <>
                  <ol className="divide-y divide-line border-y border-line">
                    {entries.map((e) => (
                      <li key={e.id} className="grid gap-x-6 gap-y-1 py-3 sm:grid-cols-[12rem_1fr]">
                        <time dateTime={e.created_at} className="text-muted tabular-nums">
                          {new Date(e.created_at).toLocaleString(undefined, {
                            dateStyle: "medium",
                            timeStyle: "short",
                          })}
                        </time>
                        <p className="[overflow-wrap:anywhere] first-letter:uppercase">
                          <strong>{person(e.actor_id)}</strong> {describe(e, person)}
                        </p>
                      </li>
                    ))}
                  </ol>
                  <div className="mt-5 grid justify-items-start gap-3">
                    <Problem>{more.error}</Problem>
                    {newest.length === PAGE && !finished && (
                      <Button
                        look="quiet"
                        busy={more.busy}
                        onClick={() =>
                          more.run(async () => {
                            const before = entries[entries.length - 1]?.id;
                            const page = await api<AuditEntry[]>(
                              "GET",
                              `${path}/audit-log?size=${PAGE}&before=${before}`,
                            );
                            setOlder([...older, ...page]);
                            setFinished(page.length < PAGE);
                          })
                        }
                      >
                        Show older activity
                      </Button>
                    )}
                  </div>
                </>
              );
            }}
          </Loaded>
        )}
      </Loaded>
    </>
  );
}
