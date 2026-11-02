import type { RunRead } from "@/shared/api/generated/model";
import type { BadgeTone, TagColor } from "@/shared/ui";

/** How a research run reads in a line: "4 of 5 found, 4 rounds". */
export function runSummary(run: RunRead): string {
  const counts = run.counts as Record<string, unknown>;
  if (run.status === "queued") return run.error ? "Trying again shortly" : "Starts within a minute";
  if (run.status === "failed_to_start") return run.error ?? "Didn't start";
  if (run.status === "no_result") return run.error ?? "Studio never answered";
  if (run.job_slot === "intent.tracking") {
    if (run.status === "running") return "Checking intent";
    if (typeof counts.items !== "number") return run.status === "failed" ? "Failed before checking anything" : "Finished";
    const hot = typeof counts.high_intent === "number" && counts.high_intent ? `, ${counts.high_intent} high intent` : "";
    return `Checked ${counts.checked ?? 0} of ${counts.items}${hot}`;
  }
  if (run.job_slot === "events.participation") {
    if (run.status === "running") return "Looking for participants";
    if (typeof counts.participations !== "number") return run.status === "failed" ? "Failed before finding anything" : "Finished";
    return `Found ${counts.participations}, ${counts.new ?? 0} new`;
  }
  if (run.job_slot === "prospecting" || run.job_slot === "prospecting.fix") {
    const company = typeof counts.company === "string" ? counts.company : "";
    if (run.status === "running") return company ? `Finding contacts at ${company}` : "Finding contacts";
    if (typeof counts.created !== "number") return run.status === "failed" ? "Failed before finding anyone" : "Finished";
    const review = typeof counts.to_review === "number" && counts.to_review ? `, ${counts.to_review} to review` : "";
    return `${company ? `${company}: ` : ""}${counts.created} new, ${counts.updated ?? 0} updated${review}`;
  }
  if (run.status === "running") return `Researching, target ${run.target_qualified ?? "?"}`;
  const qualified = typeof counts.qualified_count === "number" ? counts.qualified_count : null;
  if (qualified === null) return run.status === "failed" ? "Failed before finding anything" : "Finished";
  const rounds = typeof counts.rounds === "number" ? `, ${counts.rounds} ${counts.rounds === 1 ? "round" : "rounds"}` : "";
  return `${qualified} of ${run.target_qualified ?? "?"} found${rounds}`;
}

export function runTone(status: RunRead["status"]): BadgeTone {
  if (status === "succeeded") return "success";
  if (status === "failed" || status === "failed_to_start" || status === "no_result") return "danger";
  return "info";
}

export const RUN_STATUS_LABEL: Record<RunRead["status"], string> = { queued: "Queued", running: "Running", succeeded: "Succeeded", failed: "Failed", failed_to_start: "Didn't start", no_result: "No result" };

function minutes(seconds: unknown): string | null {
  if (typeof seconds !== "number") return null;
  if (seconds < 60) return `${seconds} s`;
  return `${Math.round(seconds / 60)} min`;
}

/** What the run log shows for a finished run. Only what the run reported: nothing is shown as a zero it didn't report. */
export function runFacts(run: RunRead): { label: string; value: string }[] {
  const counts = run.counts as Record<string, unknown>;
  const facts: { label: string; value: string }[] = [];
  const add = (label: string, value: unknown) => {
    if (typeof value === "number") facts.push({ label, value: value.toLocaleString() });
  };
  add("Accounts", counts.items);
  add("Checked", counts.checked);
  add("Errors", counts.errors);
  add("High intent alerts", counts.high_intent_alerts);
  add("MQLs qualified", counts.mql_qualified);
  add("Participants found", counts.participations);
  add("New", counts.new);
  add("To confirm", counts.to_confirm);
  add("Intent checks triggered", counts.triggers);
  add("Not in the CRM", counts.no_company);
  add("Pages not found", counts.not_found);
  add("Researched", counts.researched_count);
  add("Qualified", counts.qualified_count);
  add("Added to queues", counts.inserted);
  add("Cross-routed", counts.cross_routed_count);
  add("Skipped by Studio", counts.skipped_known_count);
  add("Duplicates dropped", counts.crm_duplicates_dropped);
  add("Possible duplicates", counts.possible_duplicates);
  add("Fallbacks", counts.exa_fallbacks);
  const duration = minutes(counts.duration_sec);
  if (duration) facts.push({ label: "Duration", value: duration });
  if (Array.isArray(counts.sources_used) && counts.sources_used.length) facts.push({ label: "Sources", value: counts.sources_used.join(", ") });
  return facts;
}

export function tierColor(tier: string | null): TagColor {
  if (tier === "A") return "green";
  if (tier === "B") return "blue";
  return "gray";
}

export function verdictTone(verdict: string | null): BadgeTone {
  if (verdict === "Target") return "success";
  if (verdict === "Needs review") return "warning";
  return "neutral";
}

const ADDRESS = /(?:https?:\/\/|\bwww\.)[^\s<>"')\]]+/gi;

export interface TextPart {
  text: string;
  url?: string;
}

/** Split text around its web addresses, so only real http(s) links ever become anchors. List separators and the end of a sentence stay out of the link. */
export function linkParts(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let at = 0;
  for (const found of text.matchAll(ADDRESS)) {
    const address = found[0].replace(/[.,;:!?]+$/, "");
    if (found.index > at) parts.push({ text: text.slice(at, found.index) });
    parts.push({ text: address, url: /^www\./i.test(address) ? `https://${address}` : address });
    at = found.index + address.length;
  }
  if (at < text.length) parts.push({ text: text.slice(at) });
  return parts;
}
