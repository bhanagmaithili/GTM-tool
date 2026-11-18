/** An agent's page, article or comparison-page draft: the JSON it writes into piece.body, read into plain fields and written back in the same shape.
 * Tolerant of the key names the agent uses; keys it does not know are kept as they were, so an edit never drops anything. */
export type Section = { heading: string; body: string; raw: Record<string, unknown> };
export type Faq = { q: string; a: string; raw: Record<string, unknown> };
/** A call to action block the agent lists in cta_blocks: where it goes (position), its words (text) and where it leads (route, an address or a path). Read only: the editor leaves cta_blocks as the agent wrote it. */
export type CtaBlock = { position: string; text: string; route: string };
/** A comparison's summary table: a head and rows of words, or a Markdown/plain string when the agent wrote it that way. */
export type Table = { head: string[]; rows: string[][] } | string;
/** A comparison's own parts after the sections (when to choose each, using them together): a heading and the words (a list is Markdown bullets). */
export type Part = { heading: string; text: string };
export type Draft = {
  h1: string; answerFirst: string; metaTitle: string; metaDescription: string; slug: string; cta: string;
  /** True when the call to action is ONE OBJECT ({text, route}): it is then in ctaBlocks (with its route) and not drawn twice. */
  ctaObject: boolean;
  ctaBlocks: CtaBlock[]; sections: Section[]; faq: Faq[];
  table: Table | null; parts: Part[]; lastVerified: string;
  raw: Record<string, unknown>;
};

const FIELDS = {
  h1: ["h1", "title", "headline"],
  answerFirst: ["answer_first", "answer", "intro", "summary"],
  metaTitle: ["meta_title", "seo_title"],
  metaDescription: ["meta_description", "seo_description"],
  slug: ["slug"],
  cta: ["cta", "call_to_action"],
} as const;
const SECTION_HEAD = ["heading", "title", "h2"];
const SECTION_BODY = ["body_md", "body", "text", "content"];
const FAQ_Q = ["question", "q"];
const FAQ_A = ["answer", "a"];

const isObj = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const keyOf = (obj: Record<string, unknown>, names: readonly string[]) => names.find((name) => name in obj) ?? names[0];
const text = (obj: Record<string, unknown>, names: readonly string[]) => {
  const found = names.find((name) => typeof obj[name] === "string" || isObj(obj[name]));
  const value = found ? obj[found] : "";
  if (isObj(value)) return String(value.text ?? value.label ?? "");
  return typeof value === "string" ? value : "";
};
const list = (obj: Record<string, unknown>, names: readonly string[]) => {
  const found = names.find((name) => Array.isArray(obj[name]));
  return found ? (obj[found] as unknown[]) : [];
};

const ctaBlocks = (data: Record<string, unknown>): CtaBlock[] => {
  const listed = list(data, ["cta_blocks", "ctas"]).filter(isObj);
  const one = FIELDS.cta.map((name) => data[name]).filter(isObj); // a cta written as an object ({text, route}) is one more block
  const blocks = [...listed, ...one].map((raw) => ({ position: text(raw, ["position"]), text: text(raw, ["text", "label", "title"]), route: text(raw, ["route", "url", "href"]) })).filter((block) => block.text.trim());
  return blocks.filter((block, index) => blocks.findIndex((other) => other.text.trim().toLowerCase() === block.text.trim().toLowerCase()) === index);
};

const cell = (value: unknown): string => {
  if (Array.isArray(value)) return value.filter((item) => item !== null && item !== "").map(cell).join("; ");
  if (isObj(value)) return Object.entries(value).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${humane(k)}: ${cell(v)}`).join("; ");
  return value === null || value === undefined ? "" : String(value).replace(/\s*\n\s*/g, " ").trim();
};
const humane = (key: string) => {
  const said = key.replace(/[_-]+/g, " ").trim();
  return said.charAt(0).toUpperCase() + said.slice(1);
};

/** The summary table whatever way the agent wrote it: rows {criterion, beacon, other, source_url} (the rival, else Other, heads the third column; a Source column only when a row has an address), other lists of
 * objects (the keys are the columns), lists of lists (the first row is the head), {columns|headers, rows}, or words. Nothing it cannot read is shown as raw JSON. */
export function tableOf(value: unknown, rival = ""): Table | null {
  if (typeof value === "string") return value.trim() ? value.trim() : null;
  let head: unknown[] | undefined;
  let rows: unknown[] | undefined;
  if (isObj(value)) {
    head = ["columns", "headers", "header", "head"].map((k) => value[k]).find(Array.isArray) as unknown[] | undefined;
    rows = ["rows", "data", "body"].map((k) => value[k]).find(Array.isArray) as unknown[] | undefined;
    if (!rows) return null;
  } else if (Array.isArray(value)) rows = value;
  if (!rows?.length) return null;
  if (rows.every((row) => isObj(row) && row.criterion && ("beacon" in row || "other" in row))) {
    const sourced = (rows as Record<string, unknown>[]).some((row) => String(row.source_url ?? "").trim());
    return { head: ["Criterion", "Beacon", rival || "Other", ...(sourced ? ["Source"] : [])], rows: (rows as Record<string, unknown>[]).map((row) => [cell(row.criterion), cell(row.beacon), cell(row.other), ...(sourced ? [String(row.source_url ?? "").trim()] : [])]) };
  }
  if (rows.every(isObj)) {
    const keys = head?.map(String) ?? [...new Set((rows as Record<string, unknown>[]).flatMap((row) => Object.keys(row)))];
    return { head: keys.map(humane), rows: (rows as Record<string, unknown>[]).map((row) => keys.map((key) => cell(row[key] ?? row[key.toLowerCase()]))) };
  }
  if (rows.every(Array.isArray)) {
    const all = rows as unknown[][];
    return head ? { head: head.map(cell), rows: all.map((row) => row.map(cell)) } : { head: all[0].map(cell), rows: all.slice(1).map((row) => row.map(cell)) };
  }
  return null;
}

/** A part written as words, a list of strings, a list of {text|point|title+body}, or {items}: the words, or one Markdown bullet each. */
export function bulletsOf(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (isObj(value)) {
    const inner = ["items", "points", "bullets", "reasons", "list"].map((k) => value[k]).find(Array.isArray);
    return inner ? bulletsOf(inner) : Object.entries(value).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `- **${humane(k)}:** ${cell(v)}`).join("\n");
  }
  if (Array.isArray(value))
    return value
      .map((item) => {
        if (!isObj(item)) return cell(item);
        const words = text(item, ["text", "point", "body", "description", "summary"]);
        const title = text(item, ["title", "heading", "name", "label"]);
        return title && words ? `**${title}:** ${words}` : words || title || cell(item);
      })
      .filter(Boolean)
      .map((said) => (/^[-*] /.test(said) ? said : `- ${said}`))
      .join("\n");
  return "";
}

/** An ISO date (2026-11-18) as '18 Nov 2026'; anything else as it was written. */
export const dayOf = (value: string): string => {
  const found = /^(\d{4})-(\d{2})-(\d{2})/.exec(value.trim());
  if (!found) return value.trim();
  const when = new Date(Date.UTC(Number(found[1]), Number(found[2]) - 1, Number(found[3])));
  return Number.isNaN(when.getTime()) ? value.trim() : `${when.getUTCDate()} ${when.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })} ${when.getUTCFullYear()}`;
};

const RIVAL = ["competitor", "competitor_name", "rival", "other_name"];

/** The draft as fields, or null when the body is not a JSON draft (plain text stays a plain text box). */
export function parseDraft(body: string, named = ""): Draft | null {
  let data: unknown;
  try {
    data = JSON.parse(body);
  } catch {
    return null;
  }
  if (!isObj(data)) return null;
  const sections = list(data, ["sections", "body_sections"]).filter(isObj).map((raw) => ({ heading: text(raw, SECTION_HEAD), body: text(raw, SECTION_BODY), raw }));
  const faq = list(data, ["faq", "faqs"]).filter(isObj).map((raw) => ({ q: text(raw, FAQ_Q), a: text(raw, FAQ_A), raw }));
  if (!sections.length && !text(data, FIELDS.h1) && !text(data, FIELDS.answerFirst) && !faq.length) return null;
  const rival = RIVAL.map((name) => data[name]).find((value): value is string => typeof value === "string" && value.trim() !== "")?.trim() || named.trim();
  const parts = (
    [
      ["when_to_choose_other", rival ? `When to choose ${rival}` : "When to choose the other option"],
      ["when_to_choose_beacon", "When to choose Beacon"],
      ["use_together", "Using them together"],
    ] as const
  ).map(([key, heading]) => ({ heading, text: bulletsOf(data[key]) })).filter((part) => part.text);
  const verified = isObj(data.last_verified) ? (data.last_verified.date ?? data.last_verified.on) : data.last_verified;
  const lastVerified = typeof verified === "string" || typeof verified === "number" ? dayOf(String(verified)) : "";
  return {
    h1: text(data, FIELDS.h1), answerFirst: text(data, FIELDS.answerFirst), metaTitle: text(data, FIELDS.metaTitle), metaDescription: text(data, FIELDS.metaDescription), slug: text(data, FIELDS.slug), cta: text(data, FIELDS.cta),
    ctaObject: FIELDS.cta.some((name) => isObj(data[name])), ctaBlocks: ctaBlocks(data), sections, faq, table: tableOf(data.summary_table, rival), parts, lastVerified, raw: data,
  };
}

/** The draft back as the text for piece.body: the original JSON with only the known fields rewritten. */
export function serializeDraft(draft: Draft): string {
  const out: Record<string, unknown> = { ...draft.raw };
  for (const [field, names] of Object.entries(FIELDS)) {
    const key = keyOf(draft.raw, names);
    const value = draft[field as keyof typeof FIELDS];
    const had = names.some((name) => name in draft.raw);
    if (field === "cta" && isObj(draft.raw[key])) out[key] = { ...(draft.raw[key] as Record<string, unknown>), text: value };
    else if (had || value) out[key] = value;
  }
  const sectionKey = keyOf(draft.raw, ["sections", "body_sections"]);
  out[sectionKey] = draft.sections.map((s) => ({ ...s.raw, [keyOf(s.raw, SECTION_HEAD)]: s.heading, [keyOf(s.raw, SECTION_BODY)]: s.body }));
  const faqKey = keyOf(draft.raw, ["faq", "faqs"]);
  if (draft.faq.length || faqKey in draft.raw) out[faqKey] = draft.faq.map((f) => ({ ...f.raw, [keyOf(f.raw, FAQ_Q)]: f.q, [keyOf(f.raw, FAQ_A)]: f.a }));
  return JSON.stringify(out, null, 2);
}

/** The agent's original draft, as the History comment keeps it (agent.py): the text after the first blank line. */
export const ORIGINAL_PREFIX = "The agent's original draft, kept here if you replace it:";
export const originalOf = (events: { kind: string; body?: string | null }[]): string | null => {
  const found = events.find((event) => event.kind === "comment" && (event.body ?? "").startsWith(ORIGINAL_PREFIX));
  return found ? (found.body as string).slice(ORIGINAL_PREFIX.length).replace(/^\s+/, "") : null;
};
