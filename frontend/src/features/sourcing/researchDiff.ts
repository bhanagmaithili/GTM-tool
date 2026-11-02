/** What's different between two research rounds, by field. */
export interface FieldChange {
  key: string;
  before: string;
  after: string;
}

// Bookkeeping fields, not findings: they change every round and say nothing about the company.
const IGNORED = new Set(["changes", "what_changed", "comment_addressed", "round", "past_context_summary", "usage", "channel", "exa_fallback"]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "";
  if (Array.isArray(value)) return value.map(show).filter(Boolean).join("; ");
  if (isRecord(value)) return Object.values(value).map(show).filter(Boolean).join(", ");
  return String(value);
}

/** Nested findings by path, so a changed funding round reads as that one field and not the whole object. */
function flatten(record: Record<string, unknown>, prefix = ""): Record<string, string> {
  return Object.entries(record).reduce<Record<string, string>>((fields, [key, value]) => {
    const path = prefix + key;
    return isRecord(value) ? { ...fields, ...flatten(value, `${path}.`) } : { ...fields, [path]: show(value) };
  }, {});
}

export function researchDiff(beforeResearch: Record<string, unknown>, afterResearch: Record<string, unknown>): FieldChange[] {
  const before = flatten(beforeResearch);
  const after = flatten(afterResearch);
  return [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter((key) => !IGNORED.has(key.split(".")[0]))
    .map((key) => ({ key, before: before[key] ?? "", after: after[key] ?? "" }))
    .filter((change) => change.before !== change.after)
    .sort((one, other) => one.key.localeCompare(other.key));
}

/** The diff against the round before, or nothing if this is the first. */
export function latestDiff(research: Record<string, unknown>, history: Record<string, unknown>[]): FieldChange[] {
  const previous = history[history.length - 1]?.research;
  return previous && typeof previous === "object" ? researchDiff(previous as Record<string, unknown>, research) : [];
}

export interface EarlierVersion {
  round: number | null;
  at: string | null;
  changes: FieldChange[];
}

/** What each earlier version changed into the one after it, newest first. The latest change is `latestDiff`. */
export function earlierVersions(history: Record<string, unknown>[]): EarlierVersion[] {
  return history
    .slice(1)
    .map((entry, index) => ({
      round: typeof entry.round === "number" ? entry.round : null,
      at: typeof entry.at === "string" ? entry.at : null,
      changes: researchDiff((history[index].research ?? {}) as Record<string, unknown>, (entry.research ?? {}) as Record<string, unknown>),
    }))
    .reverse();
}
