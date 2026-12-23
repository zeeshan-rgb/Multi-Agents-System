"use client";

import { type FormEvent, useId, useState } from "react";
import { Button, Problem, Select } from "@/components/ui";
import { money } from "@/lib/ai";
import { type AiSetup, api, type Trial, useAction } from "@/lib/api";

export function TryModel({ base, setup, onDone }: { base: string; setup: AiSetup; onDone: () => void }) {
  const id = useId();
  const { busy, error, run } = useAction();
  const [answer, setAnswer] = useState<Trial>();
  const usable = setup.models.filter(
    (m) => m.approved && setup.providers.some((p) => p.code === m.provider && p.key),
  );

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setAnswer(undefined);
    await run(async () => {
      setAnswer(
        await api<Trial>("POST", `${base}/try`, { model: form.get("model"), prompt: form.get("prompt") }),
      );
    });
    onDone(); // a failed call can cost money too
  }

  return (
    <section>
      <h2 className="text-xl font-bold">Try a model</h2>
      <p className="mt-1 mb-5 max-w-prose text-muted">
        This sends a real request, charged to your account with the provider. It is usually less than a cent.
      </p>
      {usable.length === 0 ? (
        <p>Add a key and approve one of that provider's models first.</p>
      ) : (
        <form onSubmit={submit} method="post" className="grid max-w-prose gap-4">
          <Select label="Model" name="model">
            {usable.map((m) => (
              <option key={m.ref} value={m.ref}>
                {m.name}
              </option>
            ))}
          </Select>
          <div className="grid gap-1.5">
            <label htmlFor={id} className="font-semibold">
              Message
            </label>
            <textarea
              id={id}
              name="prompt"
              required
              rows={3}
              maxLength={4000}
              defaultValue="Say hello in one short sentence."
              className="w-full rounded-md border border-muted/60 bg-white px-3 py-2"
            />
          </div>
          <Problem>{error}</Problem>
          <Button type="submit" busy={busy} className="justify-self-start">
            {busy ? "Waiting for the answer…" : "Send message"}
          </Button>
        </form>
      )}
      <div aria-live="polite">
        {answer && (
          <div className="mt-6 max-w-prose rounded-md bg-white p-4 ring-1 ring-line">
            <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">
              {answer.refused ? "The model declined to answer this message." : answer.text || "(No text)"}
            </p>
            {answer.truncated && (
              <p className="mt-2 text-muted">The answer was cut off at the length limit.</p>
            )}
            <p className="mt-3 border-t border-line pt-3 text-sm text-muted">
              {answer.model}. Cost {money(answer.cost_usd)} for {answer.input_tokens.toLocaleString("en-US")}{" "}
              tokens in and {answer.output_tokens.toLocaleString("en-US")} out, in{" "}
              {(answer.latency_ms / 1000).toFixed(1)} seconds.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
