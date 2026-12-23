"use client";

import { type FormEvent, useState } from "react";
import { Button, Problem } from "@/components/ui";
import { money } from "@/lib/ai";
import { type AiSetup, api, useAction } from "@/lib/api";

export function Models({ base, setup, onSaved }: { base: string; setup: AiSetup; onSaved: () => void }) {
  const { busy, error, run } = useAction();
  const [notice, setNotice] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const models = new FormData(event.currentTarget).getAll("model");
    setNotice("");
    if (!(await run(() => api("PUT", `${base}/models`, { models })))) return;
    setNotice("Models saved.");
    onSaved();
  }

  return (
    <section>
      <h2 className="text-xl font-bold">Approved models</h2>
      <p className="mt-1 mb-5 max-w-prose text-muted">
        Only these can be used in this workspace. Prices are per million tokens, as published by the provider;
        a token is about three quarters of an English word.
      </p>
      <form onSubmit={submit} method="post" className="grid gap-5" onChange={() => setNotice("")}>
        {setup.providers.map((p) => (
          <fieldset key={p.code}>
            <legend className="mb-1 font-semibold">{p.name}</legend>
            <ul className="divide-y divide-line border-y border-line">
              {setup.models
                .filter((m) => m.provider === p.code)
                .map((m) => (
                  <li key={m.ref}>
                    <label className="grid min-h-11 cursor-pointer grid-cols-[auto_1fr] items-center gap-x-3 py-2 sm:grid-cols-[auto_1fr_auto]">
                      <input
                        type="checkbox"
                        name="model"
                        value={m.ref}
                        defaultChecked={m.approved}
                        className="size-5 accent-action"
                      />
                      <span>{m.name}</span>
                      <span className="col-start-2 text-muted sm:col-start-3 sm:text-right">
                        {money(m.input_usd_per_mtok)} in, {money(m.output_usd_per_mtok)} out
                        {m.long_prompt_tokens && (
                          <span className="block text-sm">
                            More above {m.long_prompt_tokens.toLocaleString("en-US")} tokens in one request
                          </span>
                        )}
                      </span>
                    </label>
                  </li>
                ))}
            </ul>
          </fieldset>
        ))}
        <Problem>{error}</Problem>
        <div className="flex items-center gap-4">
          <Button type="submit" busy={busy}>
            Save models
          </Button>
          <p role="status">{notice}</p>
        </div>
      </form>
    </section>
  );
}
