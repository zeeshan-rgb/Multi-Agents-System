import { money } from "@/lib/ai";
import type { Usage } from "@/lib/api";

const OUTCOME: Record<Usage["recent"][number]["outcome"], string> = {
  ok: "Answered",
  refused: "Declined",
  rate_limited: "Too many requests",
  error: "Failed",
  timeout: "No answer in time",
  unknown: "Interrupted",
};

export function UsageReport({ usage }: { usage: Usage }) {
  return (
    <section>
      <h2 className="text-xl font-bold">Usage this month</h2>
      <p className="mt-1 mb-4 max-w-prose text-muted">
        {usage.recent.length === 0
          ? "No AI calls yet. Each one will be listed here with its cost."
          : `${money(usage.month_usd)} across all workspaces, worked out from published prices. The provider's invoice is the final word.`}
      </p>
      {usage.by_model.length > 0 && (
        <Table head={["Model", "Calls", "Tokens in", "Tokens out", "Cost"]} label="Usage by model">
          {usage.by_model.map((m) => (
            <tr key={m.model} className="border-b border-line">
              <Cell>{m.model}</Cell>
              <Cell number>{m.calls.toLocaleString("en-US")}</Cell>
              <Cell number>{m.input_tokens.toLocaleString("en-US")}</Cell>
              <Cell number>{m.output_tokens.toLocaleString("en-US")}</Cell>
              <Cell number>{money(m.cost_usd)}</Cell>
            </tr>
          ))}
        </Table>
      )}
      {usage.recent.length > 0 && (
        <>
          <h3 className="mt-8 mb-2 font-semibold">Latest calls</h3>
          <Table head={["When", "Model", "Workspace", "Result", "Seconds", "Cost"]} label="Latest calls">
            {usage.recent.map((c) => (
              <tr key={c.id} className="border-b border-line">
                <Cell>
                  {new Date(c.created_at).toLocaleString(undefined, {
                    dateStyle: "medium",
                    timeStyle: "short",
                  })}
                </Cell>
                <Cell>
                  {c.model}
                  {c.fallback_from && <span className="block text-muted">instead of {c.fallback_from}</span>}
                </Cell>
                <Cell>{c.workspace}</Cell>
                <Cell>
                  {OUTCOME[c.outcome]}
                  {c.attempt > 1 && <span className="block text-muted">attempt {c.attempt}</span>}
                </Cell>
                <Cell number>{(c.latency_ms / 1000).toFixed(1)}</Cell>
                <Cell number>
                  {c.cost_is_estimate && "up to "}
                  {money(c.cost_usd)}
                </Cell>
              </tr>
            ))}
          </Table>
        </>
      )}
    </section>
  );
}

const NUMBERS = new Set(["Calls", "Tokens in", "Tokens out", "Cost", "Seconds"]);

function Table({ head, label, children }: { head: string[]; label: string; children: React.ReactNode }) {
  return (
    // Wide tables scroll inside their own box, which keyboard users can focus to scroll too.
    // biome-ignore lint/a11y/noNoninteractiveTabindex: needed for keyboard scrolling
    <section aria-label={label} tabIndex={0} className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="border-b border-muted/60 text-left">
            {head.map((h) => (
              <th
                key={h}
                scope="col"
                className={`py-2 pr-4 font-semibold whitespace-nowrap ${NUMBERS.has(h) ? "text-right" : ""}`}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </section>
  );
}

function Cell({ number = false, children }: { number?: boolean; children: React.ReactNode }) {
  return (
    <td className={`py-2 pr-4 align-top whitespace-nowrap ${number ? "text-right" : ""}`}>{children}</td>
  );
}
