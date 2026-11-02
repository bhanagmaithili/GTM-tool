import type { QueueRow } from "@/shared/api/generated/model";
import { compactMoney } from "@/shared/lib/money";
import type { TagColor } from "@/shared/ui";

export const POSITIVE_SIGNALS: [string, string][] = [
  ["ps_impl_hiring", "PS / implementation hiring"],
  ["leadership_org_moves", "Leadership / org moves"],
  ["pr_funding_expansion", "PR / funding / expansion"],
  ["events_thought_leadership", "Events / thought leadership"],
  ["reviews_case_studies", "Reviews / case studies"],
];

export const NEGATIVE_SIGNALS: [string, string][] = [
  ["internal_ai_overlap", "Internal AI / agentic overlap"],
  ["ma_ipo_constraints", "M&A / IPO / strategic constraints"],
  ["ps_cs_contraction", "PS / CS contraction"],
  ["build_vs_buy", "Build vs buy"],
  ["ai_acquisition_for_impl", "AI acquisition for implementation"],
];

const REVIEWABLE = new Set(["pending_review", "rework_requested", "resubmitted"]);

/** Whether someone can still approve, ignore or comment on this row. Test rows never can. */
export function canReview(row: Pick<QueueRow, "status" | "is_test">): boolean {
  return !row.is_test && REVIEWABLE.has(row.status);
}

/** What the re-research button sends Studio. It's a request, not something a person said, so it doesn't read as a comment. */
export const RESEARCH_REQUEST = "refresh evidence";

export function isResearchRequest(comment: { text?: string | null }): boolean {
  return comment.text?.trim().toLowerCase() === RESEARCH_REQUEST;
}

export function negativeLabel(type: string): string {
  return NEGATIVE_SIGNALS.find(([key]) => key === type)?.[1] ?? type;
}

/** ≥ 8 green, 6-7 yellow, ≤ 5 red. */
export function scoreColor(score: number): TagColor {
  if (score >= 8) return "green";
  return score >= 6 ? "amber" : "red";
}

/** Target rows lean green and Non-target rows lean red, so a reviewer scans by colour. */
export function verdictTint(verdict: string | null | undefined): string | undefined {
  if (verdict === "Target") return "bg-tag-green-bg";
  return verdict === "Non-target" ? "bg-tag-red-bg" : undefined;
}

/** "$85M · Company filing". */
export function revenueLine(row: Pick<QueueRow, "revenue_best_value" | "revenue_best_source">): string | null {
  if (!row.revenue_best_value) return null;
  return [row.revenue_best_value, row.revenue_best_source].filter(Boolean).join(" · ");
}

/** "Funding ≥ $50M · $95M": the band with the figure that put it there. */
export function moneyLine(row: Pick<QueueRow, "money_band" | "revenue_best_usd" | "funding_total_usd">): string | null {
  if (!row.money_band) return null;
  const revenue = row.revenue_best_usd ?? null;
  const funding = row.funding_total_usd ?? null;
  const figure = row.money_band.startsWith("Funding") ? funding : (revenue ?? funding);
  if (figure === null) return row.money_band;
  const named = figure === funding && figure !== revenue ? "Funding" : "Revenue";
  return `${row.money_band} · ${row.money_band.startsWith(named) ? "" : `${named} `}${compactMoney(figure)}`;
}

/** "PE-backed · Vista 2024-08". */
export function ownershipLine(row: Pick<QueueRow, "ownership" | "owner_or_investors" | "last_round_date">): string | null {
  const round = row.last_round_date ? row.last_round_date.slice(0, 7) : null;
  const who = [row.owner_or_investors, round].filter(Boolean).join(" ");
  return [row.ownership, who].filter(Boolean).join(" · ") || null;
}

export interface SignalItem {
  detail: string;
  date: string | null;
  url: string | null;
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

export function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

export function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

/** A signal or news line. Only real web addresses come back as links. */
export function asSignal(value: unknown): SignalItem | null {
  if (typeof value === "string") return value.trim() ? { detail: value.trim(), date: null, url: null } : null;
  const item = asRecord(value);
  const detail = text(item.detail) ?? text(item.snippet) ?? text(item.title);
  if (!detail) return null;
  return { detail, date: text(item.date), url: webUrl(text(item.source_url) ?? text(item.url)) };
}

export function signalsOf(research: Record<string, unknown>, group: "positive_signals" | "negative_signals", key: string): SignalItem[] {
  return asList(asRecord(research[group])[key])
    .map(asSignal)
    .filter((item): item is SignalItem => item !== null);
}

/** A field that holds an address. One written without its scheme still links; anything else, like javascript:, never does. */
export function webUrl(value: unknown): string | null {
  const found = text(value);
  if (!found) return null;
  if (/^https?:\/\//i.test(found)) return found;
  return /^(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/?#]\S*)?$/i.test(found) ? `https://${found}` : null;
}

export const shortUrl = (url: string) => url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
