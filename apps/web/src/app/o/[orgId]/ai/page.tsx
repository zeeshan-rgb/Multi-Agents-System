"use client";

import { useState } from "react";
import { Loaded, PageHeader, Select } from "@/components/ui";
import { type AiSetup, type Limit, type Usage, useApi, type Workspace } from "@/lib/api";
import { useOrganization } from "@/lib/organization";
import { Keys } from "./keys";
import { Limits } from "./limits";
import { Models } from "./models";
import { TryModel } from "./trial";
import { UsageReport } from "./usage";

export default function Ai() {
  const { path, can } = useOrganization();
  const workspaces = useApi<Workspace[]>(`${path}/workspaces`);
  const [chosen, setChosen] = useState<string>();
  const workspace = workspaces.data?.find((w) => w.id === chosen) ?? workspaces.data?.[0];
  const base = workspace ? `${path}/workspaces/${workspace.id}/ai` : null;
  const setup = useApi<AiSetup>(base);
  const limits = useApi<Limit[]>(can("org.manage") ? `${path}/ai-limits` : null);
  const usage = useApi<Usage>(`${path}/ai-usage`);

  return (
    <>
      <PageHeader title="AI">
        Use your own keys for Claude, OpenAI and Gemini. The provider charges your account with them for every
        call.
      </PageHeader>
      <Loaded request={workspaces} what="workspaces">
        {(list) =>
          base && workspace ? (
            <div className="grid grid-cols-1 gap-12">
              {list.length > 1 && (
                <div className="max-w-sm">
                  <Select label="Workspace" value={workspace.id} onChange={(e) => setChosen(e.target.value)}>
                    {list.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.name}
                      </option>
                    ))}
                  </Select>
                </div>
              )}
              <Loaded request={setup} what="AI settings">
                {(data) => (
                  <>
                    <NextStep setup={data} limits={limits.data} />
                    {can("org.manage") && (
                      <Loaded request={limits} what="spending limits">
                        {(rows) => (
                          <Limits
                            key={workspace.id}
                            path={`${path}/ai-limits`}
                            limits={rows}
                            workspace={workspace}
                            onSaved={limits.reload}
                          />
                        )}
                      </Loaded>
                    )}
                    <Keys
                      key={`keys-${base}`}
                      base={base}
                      providers={data.providers}
                      onChange={setup.reload}
                    />
                    <Models key={`models-${base}`} base={base} setup={data} onSaved={setup.reload} />
                    <TryModel
                      key={`try-${base}`}
                      base={base}
                      setup={data}
                      onDone={() => {
                        setup.reload();
                        limits.reload();
                        usage.reload();
                      }}
                    />
                  </>
                )}
              </Loaded>
              <Loaded request={usage} what="usage">
                {(data) => <UsageReport usage={data} />}
              </Loaded>
            </div>
          ) : null
        }
      </Loaded>
    </>
  );
}

function NextStep({ setup, limits }: { setup: AiSetup; limits?: Limit[] }) {
  const failing = setup.providers.filter((p) => p.key?.health === "failing").map((p) => p.name);
  const steps = [
    limits && !limits.some((l) => !l.workspace_id && l.period === "month")
      ? "Set a monthly limit for the organization. No AI call is made without one."
      : "",
    setup.providers.every((p) => !p.key) ? "Add a key for at least one provider." : "",
    setup.models.every((m) => !m.approved) ? "Approve at least one model." : "",
    failing.length ? `Fix the key for ${failing.join(" and ")}.` : "",
  ].filter(Boolean);
  if (steps.length === 0) return null;
  return (
    <div className="rounded-md border-l-8 border-person bg-person-wash px-4 py-3">
      <p className="font-semibold">Before AI can be used here</p>
      <ul className="mt-1 list-disc pl-5">
        {steps.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ul>
    </div>
  );
}
