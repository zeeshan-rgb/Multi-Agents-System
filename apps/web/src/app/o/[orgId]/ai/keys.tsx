"use client";

import { type FormEvent, useState } from "react";
import { Button, Confirm, Field, Problem } from "@/components/ui";
import { api, type Provider, useAction } from "@/lib/api";

const HEALTH = {
  untested: "Not checked yet",
  healthy: "Working",
  failing: "Not working",
  revoked: "Removed",
};

export function Keys({
  base,
  providers,
  onChange,
}: {
  base: string;
  providers: Provider[];
  onChange: () => void;
}) {
  return (
    <section>
      <h2 className="text-xl font-bold">Provider keys</h2>
      <p className="mt-1 mb-4 max-w-prose text-muted">
        Keys are stored encrypted. After saving, nobody can see a whole key again, only its last four
        characters.
      </p>
      <ul className="divide-y divide-line border-y border-line">
        {providers.map((p) => (
          <ProviderKey key={p.code} url={`${base}/keys/${p.code}`} provider={p} onChange={onChange} />
        ))}
      </ul>
    </section>
  );
}

function ProviderKey({ url, provider, onChange }: { url: string; provider: Provider; onChange: () => void }) {
  const { name, key } = provider;
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [notice, setNotice] = useState("");
  const save = useAction();
  const check = useAction();
  const remove = useAction();

  async function runCheck() {
    setNotice("");
    await check.run(async () => {
      const { health } = await api<{ health: string }>("POST", `${url}/check`);
      setNotice(
        health === "healthy" ? "The provider accepted this key." : "The provider did not accept this key.",
      );
      onChange();
    });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = new FormData(event.currentTarget).get("key");
    if (!(await save.run(() => api("PUT", url, { key: value })))) return;
    setEditing(false);
    onChange();
    await runCheck();
  }

  return (
    <li className="grid gap-3 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-semibold">{name}</h3>
          <p className="text-muted">
            {key ? (
              <>
                Key ending in <span className="font-semibold text-ink">{key.hint}</span>.{" "}
                <span
                  className={
                    key.health === "failing" ? "rounded bg-person-wash px-1.5 font-semibold text-ink" : ""
                  }
                >
                  {HEALTH[key.health]}
                </span>
              </>
            ) : (
              "No key"
            )}
          </p>
        </div>
        {!editing && (
          <div className="flex flex-wrap gap-3">
            {key && (
              <>
                <Button look="quiet" busy={check.busy} aria-label={`Check ${name} key`} onClick={runCheck}>
                  Check
                </Button>
                <Button look="quiet" aria-label={`Remove ${name} key`} onClick={() => setRemoving(true)}>
                  Remove
                </Button>
              </>
            )}
            <Button
              look="quiet"
              aria-label={`${key ? "Replace" : "Add"} ${name} key`}
              onClick={() => {
                save.clear();
                setNotice("");
                setEditing(true);
              }}
            >
              {key ? "Replace" : "Add key"}
            </Button>
          </div>
        )}
      </div>
      {editing && (
        <form onSubmit={submit} method="post" className="grid max-w-lg gap-3">
          <Field
            label={`${name} API key`}
            name="key"
            type="password"
            autoComplete="off"
            maxLength={500}
            autoFocus
            hint={
              provider.code === "google"
                ? "Use a key from a project with billing turned on. Google may use what is sent with free keys to improve its products."
                : "Create a separate key for this app with the provider, so you can switch it off on its own."
            }
          />
          <Problem>{save.error}</Problem>
          <div className="flex gap-3">
            <Button type="submit" busy={save.busy}>
              Save key
            </Button>
            <Button look="quiet" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      <div className="-mt-3">
        <Problem>{check.error}</Problem>
        <p role="status">{notice}</p>
      </div>
      {removing && (
        <Confirm
          title={`Remove the ${name} key?`}
          action="Remove key"
          busy={remove.busy}
          error={remove.error}
          onClose={() => {
            setRemoving(false);
            remove.clear();
          }}
          onConfirm={async () => {
            if (!(await remove.run(() => api("DELETE", url)))) return;
            setRemoving(false);
            setNotice("");
            onChange();
          }}
        >
          It is deleted from this app and AI calls to {name} stop. The key stays valid with the provider until
          you delete it there.
        </Confirm>
      )}
    </li>
  );
}
