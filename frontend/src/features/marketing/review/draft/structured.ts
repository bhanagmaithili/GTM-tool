/** A structured (JSON) draft of any kind that is not a page, article or comparison page: a case study, a video script, a listing, anything the pipeline writes as JSON.
 * Read for the Preview and the Edit tab; the stored text is never changed by reading it, and an edit writes the same JSON back with every key it did not touch kept. */
import { stripSourceTags } from "./stripSourceTags";

export type Obj = Record<string, unknown>;
export const isObj = (value: unknown): value is Obj => typeof value === "object" && value !== null && !Array.isArray(value);

/** The body as a JSON object, or null when it is plain text (plain text stays a plain text box). */
export function parseDoc(body: string): Obj | null {
  let data: unknown;
  try {
    data = JSON.parse(body);
  } catch {
    return null;
  }
  return isObj(data) && Object.keys(data).length ? data : null;
}

/** Text as a person should read it: JSON already decodes ’ and friends; text that was escaped twice (a literal backslash-u) is decoded here, and source tags are hidden. */
export const plain = (value: string): string =>
  stripSourceTags(
    value
      .replace(/\\u([0-9a-fA-F]{4})/g, (_, hex: string) => String.fromCharCode(parseInt(hex, 16)))
      .replace(/\\n/g, "\n")
      .replace(/\\"/g, '"'),
  ).replace(BARE_TAG, "").replace(UTM_TOKEN, "");  // bracketed tags go first, so a bracketed id never leaves empty brackets behind

/** An unfilled link placeholder the agent left in the words ("{UTM_LINK}"): hidden, with the space before it, never shown raw. */
const UTM_TOKEN = /[ \t]*\{UTM_[A-Z_]*\}/g;
const ID = "[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}";
/** A value that is nothing but an id (an Asset ID): the Preview hides it, the stored text is untouched. */
export const bareId = (value: unknown): boolean => typeof value === "string" && new RegExp(`^\\s*${ID}\\s*$`, "i").test(value);
/** A source tag with no brackets around it ("S:fact:<id>") left in running words: hidden like the bracketed kind. */
const BARE_TAG = new RegExp(`[ \\t]*\\bS:[a-z_]+:${ID}\\b`, "gi");
const SOURCE_TOKEN = new RegExp(`\\[?S:([a-z_]+):(${ID})\\]?|${ID}`, "gi");
/** A key that says its cell cites sources ("Source", "Sources", "Cited from"). */
export const SOURCE_KEY = /source|cited|citation/i;

/** A Source cell as words: each cited fact by what it says (a fact the lookup does not know is "Approved fact"), never an id. A cell of nothing but tags and ids becomes a short list; a cell with other words keeps them and swaps each tag in place. */
export function sourceWords(text: string, names: Record<string, string> = {}): string {
  const label = (kind: string | undefined, id: string): string => (kind === undefined || kind.toLowerCase() === "fact" ? (names[id.toLowerCase()] ?? "Approved fact") : kind.toLowerCase() === "permission" ? "Client permission" : "Source");
  const said = (match: string, kind: string | undefined, id: string | undefined) => label(kind, id ?? match);
  if (text.replace(SOURCE_TOKEN, "").replace(/[\s,;|]+/g, "") === "") {
    const found = [...text.matchAll(SOURCE_TOKEN)].map((m) => said(m[0], m[1], m[2]));
    return found.length ? [...new Set(found)].join(", ") : text;
  }
  return text.replace(SOURCE_TOKEN, said);
}

const WORDS: Record<string, string> = { beacon: "Beacon", ai: "AI", seo: "SEO", roi: "ROI", url: "URL", faq: "FAQ", cta: "Call to action", kpi: "KPI", id: "ID" };
/** A key as a label: what_beacon_did -> "What Beacon did". */
export function humanise(key: string): string {
  const words = key.replace(/([a-z])([A-Z])/g, "$1 $2").split(/[_\-\s]+/).filter(Boolean).filter((word, i, all) => !(i === all.length - 1 && all.length > 1 && word.toLowerCase() === "md")).map((word) => WORDS[word.toLowerCase()] ?? word.toLowerCase());
  const said = words.join(" ");
  return said ? said.charAt(0).toUpperCase() + said.slice(1) : key;
}

const TITLE_KEYS = ["headline", "title", "h1", "name"];
/** The key that works as the heading, if the draft has one. */
export const titleKey = (doc: Obj): string | null => TITLE_KEYS.find((key) => typeof doc[key] === "string" && String(doc[key]).trim()) ?? null;

/** A case study keeps its own reading order; any other draft keeps the order the agent wrote it in. */
const CASE_ORDER = ["snapshot", "challenge", "what_beacon_did", "results"];
export const isCaseStudy = (doc: Obj): boolean => "challenge" in doc || "what_beacon_did" in doc || "snapshot" in doc;
export function orderedKeys(doc: Obj, skip: string[] = []): string[] {
  const keys = Object.keys(doc).filter((key) => !skip.includes(key));
  if (!isCaseStudy(doc)) return keys;
  return [...CASE_ORDER.filter((key) => keys.includes(key)), ...keys.filter((key) => !CASE_ORDER.includes(key))];
}

/** True when there is nothing to show for the value. */
export function empty(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  if (typeof value === "string") return !value.trim();
  if (Array.isArray(value)) return value.every(empty);
  if (isObj(value)) return Object.values(value).every(empty);
  return false;
}

/** A copy of the object with the value at the path replaced (nothing else is touched). */
export function setIn(doc: Obj, path: string[], value: unknown): Obj {
  const [head, ...rest] = path;
  if (!rest.length) return { ...doc, [head]: value };
  const child = isObj(doc[head]) ? (doc[head] as Obj) : {};
  return { ...doc, [head]: setIn(child, rest, value) };
}
