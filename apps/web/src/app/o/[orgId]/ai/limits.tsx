"use client";

import { type FormEvent, useState } from "react";
import { Button, Field, Problem } from "@/components/ui";
import { money } from "@/lib/ai";
import { api, type Limit, type Period, useAction, type Workspace } from "@/lib/api";

type Row = { workspace_id: string | null; period: Period; label: string };

export function Limits({
  path,
  limits,
  workspace,
  onSaved,
}: {
  path: string;
  limits: Limit[];
  workspace: Workspace;
  onSaved: () => void;
}) {
  const { busy, error, run } = useAction();
  const [notice, setNotice] = useState("");
  const rows: Row[] = [
    { workspace_id: null, period: "month", label: "Whole organization, per month" },
    { workspace_id: null, period: "day", label: "Whole organization, per day" },
    { workspace_id: workspace.id, period: "month", label: `${workspace.name}, per month` },
    { workspace_id: workspace.id, period: "run", label: `${workspace.name}, per agent run` },
  ];
  const find = (row: Row) =>
    limits.find((l) => l.workspace_id === row.workspace_id && l.period === row.period);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setNotice("");
    const saved = await run(async () => {
      for (const [i, row] of rows.entries()) {
        const text = String(form.get(`limit-${i}`) ?? "").trim();
        const before = find(row)?.limit_usd;
        const same = text === "" ? before === undefined : Number(text) === Number(before ?? Number.NaN);
        if (same) continue;
        await api("PUT", path, {
          workspace_id: row.workspace_id,
          period: row.period,
          limit_usd: text === "" ? null : text,
        });
      }
    });
    onSaved(); // also after an error, because earlier rows may have been saved
    if (saved) setNotice("Limits saved.");
  }

  return (
    <section>
      <h2 className="text-xl font-bold">Spending limits</h2>
      <p className="mt-1 mb-5 max-w-prose text-muted">
        In US dollars. A call is not made if it might go over a limit. Days and months follow UTC time. Leave
        a box empty for no limit.
      </p>
      <form onSubmit={submit} method="post" className="grid gap-5">
        <div className="grid gap-5 sm:grid-cols-2">
          {rows.map((row, i) => {
            const limit = find(row);
            return (
              <Field
                key={row.label}
                label={row.label}
                name={`limit-${i}`}
                type="number"
                min="0"
                max="1000000"
                step="0.01"
                required={false}
                defaultValue={limit ? String(Number(limit.limit_usd)) : ""}
                hint={
                  limit?.spent_usd == null
                    ? undefined
                    : `${money(limit.spent_usd)} used so far ${row.period === "day" ? "today" : "this month"}`
                }
              />
            );
          })}
        </div>
        <Problem>{error}</Problem>
        <div className="flex items-center gap-4">
          <Button type="submit" busy={busy}>
            Save limits
          </Button>
          <p role="status">{notice}</p>
        </div>
      </form>
    </section>
  );
}
