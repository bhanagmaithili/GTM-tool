import type { TagColor } from "@/shared/ui";
import type { BacklogStatus, Counters } from "./backlogApi";

export const STATUS: Record<BacklogStatus, { label: string; color: TagColor }> = {
  suggested: { label: "Suggested", color: "blue" },
  accepted: { label: "Accepted", color: "green" },
  scheduled: { label: "Scheduled", color: "amber" },
  done: { label: "Done", color: "gray" },
  rejected: { label: "Rejected", color: "red" },
};

/** A status this screen does not know (a new one) shows as given, in grey, and never throws. */
export const statusOf = (status: string): { label: string; color: TagColor } => STATUS[status as BacklogStatus] ?? { label: status || "Unknown", color: "gray" };

export const FILTERS = [
  { value: "suggested", label: "Suggested" },
  { value: "accepted", label: "Accepted" },
  { value: "scheduled", label: "Scheduled" },
  { value: "done", label: "Done" },
  { value: "rejected", label: "Rejected" },
] as const;

/** "5 of 8 decided were accepted; 12 still to review". The rate is over the suggestions already decided, so the ones still waiting are said apart, never counted as accepted. */
export function acceptedLine(c: Counters, waiting: number = c.suggested): string {
  const decided = c.ever_accepted + c.ever_rejected;
  const still = waiting > 0 ? `${waiting} still to review` : null;
  if (!decided || c.accept_rate === null) return still ? `None decided yet; ${still}` : "No suggestion decided yet";
  return `${c.ever_accepted} of ${decided} decided were accepted${still ? `; ${still}` : ""}`;
}

type Evidence = { source?: string | null; excerpt?: string | null; ref?: string | null; title?: string | null };
export type EvidenceLink = { href: string; label: string; title?: string };

const sitename = (href: string): string => {
  try {
    return new URL(href).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
};

/** The links an idea shows: web addresses only, each address once. A link is named by its site (beacon.li, no "www."), then " · " and its title when the evidence carries a real title field. Never a description snippet, never an ellipsis, never Studio's raw type. The same name twice gets "(2)", "(3)". */
export function evidenceLinks(evidence: Evidence[]): EvidenceLink[] {
  const seen = new Set<string>();
  const links: EvidenceLink[] = [];
  for (const e of evidence) {
    if (!e.ref || !/^https?:\/\//.test(e.ref) || seen.has(e.ref)) continue;
    seen.add(e.ref);
    const site = sitename(e.ref) || `Source ${links.length + 1}`;
    const title = (e.title ?? "").trim();
    links.push({ href: e.ref, label: title ? `${site} · ${title}` : site, title: title || undefined });
  }
  const used = new Map<string, number>();
  return links.map((l) => {
    const n = (used.get(l.label) ?? 0) + 1;
    used.set(l.label, n);
    return n === 1 ? l : { ...l, label: `${l.label} (${n})` };
  });
}

type Channel = import("./backlogApi").BacklogChannel;

/** The two counts the rail shows: ideas waiting for the owner, and ideas queued for the next runs. */
export const toReview = (c: Channel) => c.to_review ?? c.counters.suggested;
export const upNext = (c: Channel) => c.up_next ?? c.counters.accepted + c.counters.scheduled;

/** Channels grouped by motion, in the order the motions first appear. */
export function groupByMotion(channels: Channel[]): { motion: string; channels: Channel[] }[] {
  const groups = new Map<string, Channel[]>();
  for (const c of channels) groups.set(c.motion_name, [...(groups.get(c.motion_name) ?? []), c]);
  return [...groups].map(([motion, list]) => ({ motion, channels: list }));
}

/** One line for the Next run banner. Falls back to the counts while the API sends no next-run detail. */
export function nextRunLine(c: Channel): string {
  const run = c.next_run;
  const next = upNext(c);
  const by = run?.needs_theme_by ? new Date(run.needs_theme_by).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : null;
  const head = run?.sequence_name ? `${run.sequence_name}${by ? ` needs a theme by ${by}` : ""}. ` : "";
  return `${head}${next > 0 ? "The top idea in Up next becomes the theme of the next run." : "Nothing is in Up next yet: accept an idea so the next run has a theme."}`;
}

export type IdeaTab = "review" | "next" | "used";
/** The tab names a link carries (?tab=to_review | up_next | used) and the tab each opens. */
export const TAB_OF_LINK: Record<string, IdeaTab> = { to_review: "review", up_next: "next", used: "used" };
