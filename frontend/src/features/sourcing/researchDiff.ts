/** What's different between two research rounds, by field. */
export interface FieldChange {
  key: string;
  before: string;
  after: string;
}

// Bookkeeping fields, not findings: they change every round and say nothing about the company.
const IGNORED = new Set(["changes", "what_changed", "comment_addressed", "round", "past_context_summary"]);

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

export function researchDiff(before: Record<string, unknown>, after: Record<string, unknown>): FieldChange[] {
  return [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter((key) => !IGNORED.has(key))
    .map((key) => ({ key, before: show(before[key]), after: show(after[key]) }))
    .filter((change) => change.before !== change.after)
    .sort((one, other) => one.key.localeCompare(other.key));
}

/** The diff against the round before, or nothing if this is the first. */
export function latestDiff(research: Record<string, unknown>, history: Record<string, unknown>[]): FieldChange[] {
  const previous = history[history.length - 1]?.research;
  return previous && typeof previous === "object" ? researchDiff(previous as Record<string, unknown>, research) : [];
}
