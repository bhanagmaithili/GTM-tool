/** The same check the server makes on the daily agent spend cap (gtm content_sequences.agent_spend.cap_problem), so a bad value is told at once and never sent. Returns the reason in plain words, or null. */
export const CAP_MAX = 10_000;

export function capProblem(text: string): string | null {
  const t = text.trim();
  if (!/^-?\d+(\.\d{1,2})?$/.test(t)) return "The daily cap must be a number of US dollars.";
  const n = Number(t);
  if (n < 0) return "The daily cap cannot be below 0.";
  if (n > CAP_MAX) return `The daily cap cannot be above $${CAP_MAX.toLocaleString("en-US")}.`;
  return null;
}
