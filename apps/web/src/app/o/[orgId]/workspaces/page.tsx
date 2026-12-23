"use client";

import { type FormEvent, useState } from "react";
import { Button, Confirm, Field, Loaded, PageHeader, Problem } from "@/components/ui";
import { api, useAction, useApi, type Workspace } from "@/lib/api";
import { useOrganization } from "@/lib/organization";

export default function Workspaces() {
  const { path, can } = useOrganization();
  const manage = can("workspaces.manage");
  const workspaces = useApi<Workspace[]>(`${path}/workspaces`);
  const [renaming, setRenaming] = useState<string>();
  const [deleting, setDeleting] = useState<Workspace>();
  const create = useAction();
  const rename = useAction();
  const remove = useAction();

  async function submitNew(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const name = new FormData(form).get("name");
    if (!(await create.run(() => api("POST", `${path}/workspaces`, { name })))) return;
    form.reset();
    workspaces.reload();
  }

  async function submitName(event: FormEvent<HTMLFormElement>, workspace: Workspace) {
    event.preventDefault();
    const name = new FormData(event.currentTarget).get("name");
    if (!(await rename.run(() => api("PATCH", `${path}/workspaces/${workspace.id}`, { name })))) return;
    setRenaming(undefined);
    workspaces.reload();
  }

  return (
    <>
      <PageHeader title="Workspaces">
        Keep separate projects or products apart. Every member of the organization can see all of its
        workspaces.
      </PageHeader>
      <Loaded request={workspaces} what="workspaces">
        {(list) => (
          <ul className="divide-y divide-line border-y border-line">
            {list.map((w) => (
              <li key={w.id} className="py-4">
                {renaming === w.id ? (
                  <form onSubmit={(e) => submitName(e, w)} method="post" className="grid gap-3">
                    <Field
                      label="Workspace name"
                      name="name"
                      defaultValue={w.name}
                      maxLength={100}
                      autoFocus
                    />
                    <Problem>{rename.error}</Problem>
                    <div className="flex gap-3">
                      <Button type="submit" busy={rename.busy}>
                        Save name
                      </Button>
                      <Button look="quiet" onClick={() => setRenaming(undefined)}>
                        Cancel
                      </Button>
                    </div>
                  </form>
                ) : (
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-semibold [overflow-wrap:anywhere]">{w.name}</p>
                      <p className="text-muted">Created {new Date(w.created_at).toLocaleDateString()}</p>
                    </div>
                    {manage && (
                      <div className="flex gap-3">
                        <Button
                          look="quiet"
                          aria-label={`Rename ${w.name}`}
                          onClick={() => {
                            rename.clear();
                            setRenaming(w.id);
                          }}
                        >
                          Rename
                        </Button>
                        {list.length > 1 && (
                          <Button look="quiet" aria-label={`Delete ${w.name}`} onClick={() => setDeleting(w)}>
                            Delete
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>

      {manage && (
        <form onSubmit={submitNew} method="post" className="mt-10 grid max-w-sm gap-4">
          <h2 className="text-xl font-bold">Add a workspace</h2>
          <Field label="Name" name="name" maxLength={100} autoComplete="off" />
          <Problem>{create.error}</Problem>
          <Button type="submit" busy={create.busy} className="justify-self-start">
            Add workspace
          </Button>
        </form>
      )}

      {deleting && (
        <Confirm
          title={`Delete ${deleting.name}?`}
          action="Delete workspace"
          busy={remove.busy}
          error={remove.error}
          onClose={() => {
            setDeleting(undefined);
            remove.clear();
          }}
          onConfirm={async () => {
            if (!(await remove.run(() => api("DELETE", `${path}/workspaces/${deleting.id}`)))) return;
            setDeleting(undefined);
            workspaces.reload();
          }}
        >
          Nobody will be able to open it. There is no way to restore it from this app.
        </Confirm>
      )}
    </>
  );
}
