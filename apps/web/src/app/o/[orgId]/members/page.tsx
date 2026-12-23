"use client";

import { type FormEvent, useState } from "react";
import { Button, Confirm, Field, Loaded, PageHeader, Problem, Select } from "@/components/ui";
import { api, type Invitation, type Member, type Role, useAction, useApi } from "@/lib/api";
import { useOrganization } from "@/lib/organization";
import { ROLE_ORDER, ROLES } from "@/lib/roles";

export default function Members() {
  const { organization, me, path, can, reload } = useOrganization();
  const manage = can("members.manage");
  const members = useApi<Member[]>(`${path}/members`);
  const invitations = useApi<Invitation[]>(manage ? `${path}/invitations` : null);
  const roles = ROLE_ORDER.filter((r) => r !== "owner" || can("org.own"));
  const [removing, setRemoving] = useState<Member>();
  const [notice, setNotice] = useState("");
  const change = useAction();
  const invite = useAction();
  const remove = useAction();
  const revoke = useAction();

  async function sendInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setNotice("");
    const sent = await invite.run(async () => {
      await api("POST", `${path}/invitations`, { email: data.get("email"), role: data.get("role") });
    });
    if (!sent) return;
    form.reset();
    setNotice(`Invitation sent to ${data.get("email")}.`);
    invitations.reload();
  }

  async function changeRole(member: Member, role: Role) {
    setNotice("");
    const saved = await change.run(() => api("PATCH", `${path}/members/${member.id}`, { role }));
    if (saved) setNotice(`${member.display_name} is now ${ROLES[role].name}.`);
    members.reload();
    if (member.user_id === me.id) reload(); // your own permissions may have changed
  }

  return (
    <>
      <PageHeader title="Members">
        People who can sign in to {organization.name}, and what each may do.
      </PageHeader>
      <p role="status" className={notice ? "mb-4 font-semibold" : ""}>
        {notice}
      </p>
      <Problem>{change.error}</Problem>

      <Loaded request={members} what="members">
        {(list) => (
          <ul className="divide-y divide-line border-y border-line">
            {list.map((m) => {
              const editable = manage && (m.role !== "owner" || can("org.own"));
              return (
                <li key={m.id} className="grid items-center gap-3 py-4 sm:grid-cols-[1fr_11rem_6rem]">
                  <div className="min-w-0">
                    <p className="truncate font-semibold">
                      {m.display_name}
                      {m.user_id === me.id && <span className="font-normal text-muted"> (you)</span>}
                    </p>
                    <p className="truncate text-muted">{m.email}</p>
                  </div>
                  {editable ? (
                    <select
                      aria-label={`Role for ${m.display_name}`}
                      value={m.role}
                      disabled={change.busy}
                      onChange={(e) => changeRole(m, e.target.value as Role)}
                      className="min-h-11 rounded-md border border-muted/60 bg-white px-2"
                    >
                      {roles.map((r) => (
                        <option key={r} value={r}>
                          {ROLES[r].name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <p>{ROLES[m.role].name}</p>
                  )}
                  {editable && m.user_id !== me.id && (
                    <Button
                      look="quiet"
                      aria-label={`Remove ${m.display_name}`}
                      onClick={() => setRemoving(m)}
                    >
                      Remove
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Loaded>

      {manage && (
        <div className="mt-12 grid gap-10 lg:grid-cols-2">
          <form onSubmit={sendInvitation} method="post" className="grid content-start gap-4">
            <h2 className="text-xl font-bold">Invite someone</h2>
            <Field label="Email" name="email" type="email" autoComplete="off" />
            <Select label="Role" name="role" defaultValue="developer">
              {roles.map((r) => (
                <option key={r} value={r}>
                  {ROLES[r].name}: {ROLES[r].can}
                </option>
              ))}
            </Select>
            <Problem>{invite.error}</Problem>
            <Button type="submit" busy={invite.busy} className="justify-self-start">
              Send invitation
            </Button>
          </form>

          <section>
            <h2 className="mb-3 text-xl font-bold">Waiting for a reply</h2>
            <Problem>{revoke.error}</Problem>
            <Loaded request={invitations} what="invitations">
              {(list) =>
                list.length === 0 ? (
                  <p className="text-muted">Nobody. Invitations appear here until they are accepted.</p>
                ) : (
                  <ul className="grid gap-3">
                    {list.map((i) => (
                      <li
                        key={i.id}
                        className="flex items-center justify-between gap-3 rounded-md border-l-8 border-person bg-person-wash py-3 pr-3 pl-4"
                      >
                        <div className="min-w-0">
                          <p className="truncate font-semibold">{i.email}</p>
                          <p className="text-sm">
                            {ROLES[i.role].name}, expires {new Date(i.expires_at).toLocaleDateString()}
                          </p>
                        </div>
                        <Button
                          look="quiet"
                          disabled={revoke.busy}
                          aria-label={`Cancel invitation for ${i.email}`}
                          onClick={async () => {
                            await revoke.run(() => api("DELETE", `${path}/invitations/${i.id}`));
                            invitations.reload();
                          }}
                        >
                          Cancel
                        </Button>
                      </li>
                    ))}
                  </ul>
                )
              }
            </Loaded>
          </section>
        </div>
      )}

      {removing && (
        <Confirm
          title={`Remove ${removing.display_name}?`}
          action="Remove member"
          busy={remove.busy}
          error={remove.error}
          onClose={() => {
            setRemoving(undefined);
            remove.clear();
          }}
          onConfirm={async () => {
            if (!(await remove.run(() => api("DELETE", `${path}/members/${removing.id}`)))) return;
            setNotice(`${removing.display_name} was removed.`);
            setRemoving(undefined);
            members.reload();
          }}
        >
          They lose access to {organization.name} immediately. You can invite them again later.
        </Confirm>
      )}
    </>
  );
}
