/**
 * Readers for the research JSON the classic intel pipeline stores: the meeting's
 * web-intel run (research_data) and the account's enrichment cache. Every field
 * is optional and loosely shaped, so each reader checks before it trusts.
 */

type Json = Record<string, unknown> | null | undefined;

const isObject = (value: unknown): value is Record<string, unknown> => Boolean(value) && typeof value === "object" && !Array.isArray(value);
const text = (value: unknown): string | null => (typeof value === "string" && value.trim() ? value.trim() : null);
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const strings = (value: unknown): string[] => list(value).map(text).filter((item): item is string => Boolean(item));

/** Only web links: anything else (javascript:, data:) is dropped. */
export function safeUrl(value: unknown): string | null {
  const url = text(value);
  return url && /^https?:\/\//i.test(url) ? url : null;
}

export interface Stakeholder {
  name: string;
  title: string | null;
  persona: string | null;
  status: string | null;
  linkedin: string | null;
  focus: string | null;
  talkTrack: string | null;
  questions: string[];
}

export function stakeholders(research: Json): Stakeholder[] {
  const intel = isObject(research?.attendee_intelligence) ? research.attendee_intelligence : null;
  return list(intel?.stakeholder_cards)
    .filter(isObject)
    .map((card) => ({
      name: text(card.name) ?? "Unnamed",
      title: text(card.title) ?? text(card.role_label),
      persona: text(card.persona),
      status: text(card.status),
      linkedin: safeUrl(card.linkedin_url),
      focus: text(card.likely_focus),
      talkTrack: text(card.talk_track),
      questions: strings(card.questions_to_ask),
    }));
}

export function coverage(research: Json): { score: number | null; attending: string[]; missing: string[] } | null {
  const intel = isObject(research?.attendee_intelligence) ? research.attendee_intelligence : null;
  const c = isObject(intel?.committee_coverage) ? intel.committee_coverage : null;
  if (!c) return null;
  const labels = (value: unknown) => list(value).filter(isObject).map((role) => text(role.label) ?? text(role.role)).filter((label): label is string => Boolean(label));
  return { score: typeof c.coverage_score === "number" ? c.coverage_score : null, attending: labels(c.attending_roles), missing: labels(c.missing_roles) };
}

export const plan = (research: Json): string[] => strings(research?.meeting_recommendations);

export interface Item {
  title: string;
  snippet: string | null;
  url: string | null;
  meta: string | null;
}

function items(value: unknown, meta?: (item: Record<string, unknown>) => string | null): Item[] {
  return list(value)
    .filter(isObject)
    .map((item) => ({
      title: text(item.title) ?? text(item.name) ?? text(item.competitor) ?? text(item.signal) ?? "",
      snippet: text(item.snippet) ?? text(item.summary) ?? text(item.description),
      url: safeUrl(item.url) ?? safeUrl(item.source_url) ?? safeUrl(item.link),
      meta: meta ? meta(item) : null,
    }))
    .filter((item) => item.title || item.snippet);
}

function unique(found: Item[], limit: number): Item[] {
  const seen = new Set<string>();
  return found.filter((item) => {
    const key = (item.title || item.snippet || "").toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).slice(0, limit);
}

export const whyNow = (research: Json): Item[] => items(research?.why_now_signals).slice(0, 6);

export function news(research: Json, account: Json): Item[] {
  const dated = (item: Record<string, unknown>) => [text(item.source), text(item.published)].filter(Boolean).join(" · ") || null;
  return unique([...items(research?.recent_news), ...items(account?.google_news, dated), ...items(research?.google_news, dated)], 6);
}

export const milestones = (research: Json): Item[] => items(research?.milestones).slice(0, 5);

export function competitors(research: Json, account: Json): Item[] {
  return unique([...items(research?.competitive_landscape), ...items(account?.competitive_landscape_v2)], 6);
}

export const battlecards = (research: Json): Item[] => items(research?.relevant_battlecards, (card) => text(card.category)).slice(0, 6);

export interface Angle {
  starter: string | null;
  angle: string | null;
  whyNow: string | null;
  pains: string[];
  talkingPoints: string[];
}

/** The ICP research's way in: the opener, the Beacon angle, their pains and the talking points. */
export function angle(research: Json, account: Json): Angle | null {
  const snapshot = isObject(research?.company_snapshot) ? research.company_snapshot : {};
  const icp = isObject(account?.icp_analysis) ? account.icp_analysis : {};
  const summary = isObject(account?.ai_summary) ? account.ai_summary : {};
  const found: Angle = {
    starter: text(snapshot.conversation_starter) ?? text(icp.conversation_starter),
    angle: text(snapshot.beacon_angle) ?? text(icp.beacon_angle),
    whyNow: text(snapshot.why_now_summary) ?? text(icp.why_now),
    pains: strings(snapshot.pain_points).length ? strings(snapshot.pain_points) : strings(icp.pain_points).length ? strings(icp.pain_points) : strings(summary.pain_points),
    talkingPoints: strings(snapshot.talking_points).length ? strings(snapshot.talking_points) : strings(summary.talking_points),
  };
  return found.starter || found.angle || found.whyNow || found.pains.length || found.talkingPoints.length ? found : null;
}

/** Buying signals from the account's intent research: implementation hiring and funding. */
export function intent(research: Json, account: Json): { hiring: string[]; funding: string | null } | null {
  const source = isObject(account?.intent_signals) ? account.intent_signals : isObject(research?.intent_signals) ? research.intent_signals : null;
  if (!source) return null;
  const hiring = list(source.ps_hiring).filter(isObject).map((role) => text(role.title)).filter((title): title is string => Boolean(title)).slice(0, 6);
  const funding = list(source.funding).filter(isObject).map((round) => text(round.snippet) ?? text(round.title))[0] ?? null;
  return hiring.length || funding ? { hiring, funding } : null;
}

export interface FoundPerson {
  name: string;
  title: string | null;
  email: string | null;
  linkedin: string | null;
}

/** People Hunter found at the account (a flat list or {contacts: [...]}). */
export function hunterPeople(account: Json, research: Json): FoundPerson[] {
  const raw = account?.hunter_contacts ?? research?.hunter_contacts;
  const people = Array.isArray(raw) ? raw : isObject(raw) ? list(raw.contacts) : [];
  return people
    .filter(isObject)
    .map((person) => ({
      name: [text(person.first_name), text(person.last_name)].filter(Boolean).join(" ") || text(person.name) || text(person.email) || "Unknown",
      title: text(person.title) ?? text(person.position),
      email: text(person.email) ?? text(person.value),
      linkedin: safeUrl(person.linkedin_url) ?? safeUrl(person.linkedin),
    }))
    .slice(0, 6);
}

export function background(research: Json): { summary: string | null; founded: string | null; url: string | null } | null {
  const b = isObject(research?.company_background) ? research.company_background : null;
  if (!b) return null;
  const summary = text(b.description) ?? text(b.extract);
  return summary ? { summary, founded: text(b.founded) ?? (typeof b.founded === "number" ? String(b.founded) : null), url: safeUrl(b.url) } : null;
}

export function websiteAnalysis(research: Json): [string, string][] {
  const w = isObject(research?.website_analysis) ? research.website_analysis : {};
  return Object.entries(w)
    .map(([key, value]): [string, string | null] => [key, text(value)])
    .filter((entry): entry is [string, string] => Boolean(entry[1]))
    .slice(0, 8);
}

/** What the tl;dv recording captured, for the outcome tab. */
export function recordingInsights(recording: Json): {
  actionItems: string[];
  highlights: string[];
  topics: string[];
  risks: string[];
  sentiment: string | null;
  followUp: string | null;
  transcript: string | null;
} | null {
  if (!isObject(recording)) return null;
  const textsOf = (value: unknown) => list(value).map((item) => (isObject(item) ? text(item.text) ?? text(item.title) ?? text(item.description) : text(item))).filter((item): item is string => Boolean(item));
  // tl;dv's API wraps its transcript and highlights as {data: [...]}, which is how the sync stores them.
  const rows = (value: unknown): unknown => (isObject(value) && Array.isArray(value.data) ? value.data : value);
  const turns = rows(recording.transcript);
  const transcript = Array.isArray(turns)
    ? turns.filter(isObject).map((turn) => `${text(turn.speaker) ?? "Speaker"}: ${text(turn.text) ?? ""}`).join("\n") || null
    : text(recording.transcript);
  return {
    actionItems: textsOf(recording.action_items).slice(0, 10),
    highlights: textsOf(rows(recording.highlights)).slice(0, 8),
    topics: textsOf(recording.topics).slice(0, 8),
    risks: textsOf(recording.risks).slice(0, 6),
    sentiment: text(recording.sentiment) ?? (isObject(recording.sentiment) ? text(recording.sentiment.label) : null),
    followUp: text(recording.follow_up_email_draft),
    transcript,
  };
}
