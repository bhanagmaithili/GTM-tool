import { Tag } from "@/shared/ui";
import type { SlotItem } from "./planApi";
import type { ResearchKeyword } from "./researchApi";

const PRIMARY = "high";

/** The research set in the brief: keywords the Research agent ranked high are the primary ones, the rest are secondary, each with the agent's intent word and why it picked it; Search Console and hand-typed keywords show their impressions.
 * Read only: the set itself is approved on Content > Research. */
export function KeywordList({ keywords, approved }: { keywords: ResearchKeyword[]; approved: boolean }) {
  if (!keywords.length) return null;
  const primary = keywords.filter((k) => (k.priority ?? "").toLowerCase() === PRIMARY);
  const rest = keywords.filter((k) => (k.priority ?? "").toLowerCase() !== PRIMARY);
  const group = (title: string, list: ResearchKeyword[]) =>
    list.length ? (
      <div className="flex flex-col gap-1" aria-label={title}>
        <p className="text-xs font-medium text-fg-muted">{title}</p>
        <ul className="flex flex-col gap-1 text-sm">
          {list.map((k) => (
            <li key={k.keyword} className="flex flex-wrap items-baseline gap-x-2">
              <span>{k.keyword}</span>
              {k.intent ? <Tag color="gray">{k.intent}</Tag> : null}
              {k.source !== "research" ? <span className="text-xs text-fg-muted">{k.impressions} impressions</span> : null}
              {k.why ? <span className="text-xs text-fg-muted">{k.why}</span> : null}
            </li>
          ))}
        </ul>
      </div>
    ) : null;
  return (
    <section aria-label="Keywords from research" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <h3 className="text-sm font-semibold">Keywords from research {approved ? null : <span className="font-normal text-fg-muted">(waiting for approval)</span>}</h3>
      {group("Primary", primary)}
      {group(primary.length ? "Secondary" : "Keywords", rest)}
    </section>
  );
}

/** The research's top question for the slot, beside the Angle choice: the agent recommends no angle itself, so this is a hint, never filled in. */
export function AngleHint({ item }: { item: SlotItem }) {
  const first = item.research_themes?.[0];
  if (!first || item.slot_state === "triggered") return null;
  return <p className="text-xs text-fg-muted">Research suggests starting from: {first}</p>;
}
