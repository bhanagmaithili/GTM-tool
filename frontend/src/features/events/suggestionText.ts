import { humanise } from "./logistics/shared";

const NAME_KEYS = ["name", "company_name", "account_name", "person", "item", "title", "label", "company", "domain", "company_id", "item_id"];
const SKIP = new Set(["id", "company_id", "item_id", "account_id"]);

function plain(value: unknown): string {
  if (value === null || value === undefined || value === "") return "None";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return value.toLocaleString();
  if (Array.isArray(value)) return value.map(plain).join(", ");
  if (typeof value === "object") return Object.entries(value as Record<string, unknown>).map(([key, item]) => `${humanise(key)} ${plain(item)}`).join(", ");
  return String(value);
}

/** One agent suggestion (a record whose shape the agent chooses) as a readable line: its name first, then each other figure as "Label: value". Never raw JSON. */
export function suggestionText(suggestion: Record<string, unknown>): { name: string; detail: string } {
  const nameKey = NAME_KEYS.find((key) => typeof suggestion[key] === "string" && suggestion[key]) ?? null;
  const name = nameKey ? String(suggestion[nameKey]) : "Suggestion";
  const detail = Object.entries(suggestion)
    .filter(([key, value]) => key !== nameKey && !SKIP.has(key) && value !== null && value !== undefined && value !== "")
    .map(([key, value]) => `${humanise(key)}: ${plain(value)}`)
    .join(" · ");
  return { name, detail };
}
