"use client";

import { type FormEvent, useState } from "react";
import { Button, Confirm, Field, PageHeader, Problem } from "@/components/ui";
import { api, useAction } from "@/lib/api";
import { useOrganization } from "@/lib/organization";

export default function Settings() {
  const { organization, path, can, reload } = useOrganization();
  const [notice, setNotice] = useState("");
  const [leaving, setLeaving] = useState(false);
  const save = useAction();
  const leave = useAction();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = new FormData(event.currentTarget).get("name");
    setNotice("");
    if (!(await save.run(() => api("PATCH", path, { name })))) return;
    setNotice("Name saved.");
    reload();
  }

  return (
    <>
      <PageHeader title="Settings" />
      {can("org.manage") ? (
        <form onSubmit={submit} method="post" className="grid max-w-sm gap-4">
          <Field label="Organization name" name="name" defaultValue={organization.name} maxLength={100} />
          <Problem>{save.error}</Problem>
          <div className="flex items-center gap-4">
            <Button type="submit" busy={save.busy}>
              Save name
            </Button>
            <p role="status">{notice}</p>
          </div>
        </form>
      ) : (
        <p className="text-muted">Only owners and admins can change organization settings.</p>
      )}

      <section className="mt-12 grid max-w-prose justify-items-start gap-3 border-t border-line pt-8">
        <h2 className="text-xl font-bold">Leave this organization</h2>
        <p className="text-muted">
          You lose access immediately and need a new invitation to return. The last owner cannot leave.
        </p>
        <Button look="quiet" onClick={() => setLeaving(true)}>
          Leave organization
        </Button>
      </section>

      {leaving && (
        <Confirm
          title={`Leave ${organization.name}?`}
          action="Leave organization"
          busy={leave.busy}
          error={leave.error}
          onClose={() => {
            setLeaving(false);
            leave.clear();
          }}
          onConfirm={() =>
            leave.run(async () => {
              await api("POST", `${path}/leave`);
              window.location.assign("/");
            })
          }
        >
          You will need a new invitation to come back.
        </Confirm>
      )}
    </>
  );
}
