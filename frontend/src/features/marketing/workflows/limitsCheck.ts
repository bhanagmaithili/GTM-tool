/** The same check the server makes on a pair of length limits (gtm content_sequences.agent_contract.limit_problem), so a bad pair is told at once and never sent. Returns the reason in plain words, or null. */
export const LIMIT_MAX = 1_000_000;

const whole = (text: string): number | null => (/^\d+$/.test(text.trim()) ? Number(text.trim()) : null);

export function limitProblem(minText: string, maxText: string): string | null {
  const low = whole(minText), high = whole(maxText);
  if (low === null || high === null) return /^-\d+$/.test(minText.trim()) ? "The minimum cannot be below 0." : "Minimum and maximum must be whole numbers.";
  if (high > LIMIT_MAX) return `The maximum cannot be above ${LIMIT_MAX.toLocaleString("en-US")} characters.`;
  if (low >= high) return "The minimum must be smaller than the maximum.";
  return null;
}

/** The channel types that have a length limit; every other type shows no Limits block. */
export const LIMIT_TYPES = ["piece", "ai_answers", "community_answer"];
