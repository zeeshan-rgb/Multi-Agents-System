"use client";

import Link from "next/link";
import { Loaded, PageHeader } from "@/components/ui";
import { type Invitation, type Member, useApi, type Workspace } from "@/lib/api";
import { useOrganization } from "@/lib/organization";
import { ROLES } from "@/lib/roles";

const NOT_BUILT = [
  ["AI providers", "Connect Claude, OpenAI or Gemini with your own key and spending limits."],
  ["Agents and approvals", "Give agents work, and decide on anything risky."],
  ["Data questions", "Ask about your business data and see the query behind each answer."],
  ["Code fixes", "Turn a bug report into a tested pull request."],
];

export default function Overview() {
  const { organization, path, can } = useOrganization();
  const members = useApi<Member[]>(`${path}/members`);
  const workspaces = useApi<Workspace[]>(`${path}/workspaces`);
  const invitations = useApi<Invitation[]>(can("members.manage") ? `${path}/invitations` : null);
  const base = `/o/${organization.id}`;
  const waiting = invitations.data?.length ?? 0;

  return (
    <>
      <PageHeader title={organization.name}>
        You are {/^[aeiou]/i.test(ROLES[organization.role].name) ? "an" : "a"}{" "}
        {ROLES[organization.role].name.toLowerCase()} here. You can {ROLES[organization.role].can}.
      </PageHeader>

      {waiting > 0 && (
        <p className="mb-8 rounded-md border-l-8 border-person bg-person-wash px-4 py-3">
          {waiting === 1 ? "1 person has" : `${waiting} people have`} not accepted an invitation yet.{" "}
          <Link className="font-semibold underline underline-offset-4" href={`${base}/members`}>
            Review invitations
          </Link>
        </p>
      )}

      <div className="grid gap-x-12 gap-y-10 lg:grid-cols-[3fr_2fr]">
        <section>
          <h2 className="mb-3 text-xl font-bold">People</h2>
          <Loaded request={members} what="members">
            {(list) => (
              <>
                <ul className="divide-y divide-line border-y border-line">
                  {list.slice(0, 5).map((m) => (
                    <li key={m.id} className="flex justify-between gap-4 py-3">
                      <span className="min-w-0 truncate font-semibold">{m.display_name}</span>
                      <span className="text-muted">{ROLES[m.role].name}</span>
                    </li>
                  ))}
                </ul>
                <Link className="mt-3 inline-block underline underline-offset-4" href={`${base}/members`}>
                  {list.length === 1 && can("members.manage")
                    ? "Invite your team"
                    : `See all members (${list.length})`}
                </Link>
              </>
            )}
          </Loaded>

          <h2 className="mt-10 mb-3 text-xl font-bold">Workspaces</h2>
          <Loaded request={workspaces} what="workspaces">
            {(list) => (
              <ul className="divide-y divide-line border-y border-line">
                {list.map((w) => (
                  <li key={w.id} className="py-3 font-semibold [overflow-wrap:anywhere]">
                    {w.name}
                  </li>
                ))}
              </ul>
            )}
          </Loaded>
        </section>

        <section>
          <h2 className="mb-1 text-xl font-bold">Not available yet</h2>
          <p className="mb-4 text-muted">These parts of the product are still being built.</p>
          <dl className="grid gap-4">
            {NOT_BUILT.map(([name, text]) => (
              <div key={name}>
                <dt className="font-semibold">{name}</dt>
                <dd className="text-muted">{text}</dd>
              </div>
            ))}
          </dl>
        </section>
      </div>
    </>
  );
}
