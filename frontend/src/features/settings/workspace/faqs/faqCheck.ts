import type { FaqSourceCheck } from "@/shared/api/generated/model";

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** What the meetings source read at the last run: where each call's text came from, what was cut, and which extractor ran. Empty when it read nothing. */
function readDetail(source: FaqSourceCheck): string {
  const calls = source.calls ?? 0;
  const from = [source.notes_text ? `notes_text ${source.notes_text}` : "", source.tldv ? `tl;dv ${source.tldv}` : ""].filter(Boolean).join(", ");
  const parts = [
    calls > 0 ? `${plural(calls, "call", "calls")}${from ? `: ${from}` : ""}` : "",
    source.cut_at_cap ? `${source.cut_at_cap} cut at the cap and replaced by tl;dv` : "",
    source.cut ? `${source.cut} still cut` : "",
    source.no_turns ? `${source.no_turns} had no turns` : "",
    source.partner_calls ? `${source.partner_calls} Partnerships` : "",
    source.note ?? "",
  ].filter(Boolean);
  return parts.join("; ");
}

/** One source in the Suggestions note: "email 2", "meetings 1 (9 calls: notes_text 6, tl;dv 3; 1 still cut; model: 2 calls, ...)", or why it failed. */
export function sourceNote(source: FaqSourceCheck): string {
  if (source.error) return `${source.source} failed (${source.error})`;
  const detail = readDetail(source);
  return `${source.source} ${source.found}${detail ? ` (${detail})` : ""}`;
}
