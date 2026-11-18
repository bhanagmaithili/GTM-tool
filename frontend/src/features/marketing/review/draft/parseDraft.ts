/** An agent's page, article or comparison-page draft: the JSON it writes into piece.body, read into plain fields and written back in the same shape.
 * Tolerant of the key names the agent uses; keys it does not know are kept as they were, so an edit never drops anything. */
export type Section = { heading: string; body: string; raw: Record<string, unknown> };
export type Faq = { q: string; a: string; raw: Record<string, unknown> };
/** A call to action block the agent lists in cta_blocks: where it goes (position), its words (text) and where it leads (route, an address or a path). Read only: the editor leaves cta_blocks as the agent wrote it. */
export type CtaBlock = { position: string; text: string; route: string };
export type Draft = { h1: string; answerFirst: string; metaTitle: string; metaDescription: string; slug: string; cta: string; ctaBlocks: CtaBlock[]; sections: Section[]; faq: Faq[]; raw: Record<string, unknown> };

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

const ctaBlocks = (data: Record<string, unknown>): CtaBlock[] =>
  list(data, ["cta_blocks", "ctas"]).filter(isObj).map((raw) => ({ position: text(raw, ["position"]), text: text(raw, ["text", "label", "title"]), route: text(raw, ["route", "url", "href"]) })).filter((block) => block.text.trim());

/** The draft as fields, or null when the body is not a JSON draft (plain text stays a plain text box). */
export function parseDraft(body: string): Draft | null {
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
  return { h1: text(data, FIELDS.h1), answerFirst: text(data, FIELDS.answerFirst), metaTitle: text(data, FIELDS.metaTitle), metaDescription: text(data, FIELDS.metaDescription), slug: text(data, FIELDS.slug), cta: text(data, FIELDS.cta), ctaBlocks: ctaBlocks(data), sections, faq, raw: data };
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
