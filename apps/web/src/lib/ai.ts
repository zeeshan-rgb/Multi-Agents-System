const PROVIDERS: Record<string, string> = {
  anthropic: "Anthropic (Claude)",
  openai: "OpenAI",
  google: "Google (Gemini)",
};

export const providerName = (code = "") => PROVIDERS[code] ?? code;

/** Small amounts keep four decimals, because one call often costs less than a cent. */
export function money(value: string | number): string {
  const amount = Number(value);
  if (amount > 0 && amount < 0.0001) return "under $0.0001";
  return `$${amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`;
}
