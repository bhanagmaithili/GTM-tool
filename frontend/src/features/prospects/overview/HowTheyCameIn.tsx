import type { ProspectDetail } from "@/shared/api/generated/model";
import { ATTRIBUTION_FIELDS } from "@/features/intake/mapping";
import { ATTRIBUTION_LABELS, CLICK_ID_FIELDS, CLICK_ID_LABELS, channelOf, type Attribution } from "@/features/intake/attribution";

const FACTS = [...ATTRIBUTION_FIELDS.filter((key) => key !== "landing_page_url"), ...CLICK_ID_FIELDS] as const;
const labelOf = (key: (typeof FACTS)[number]) => (key in CLICK_ID_LABELS ? CLICK_ID_LABELS[key as keyof typeof CLICK_ID_LABELS] : ATTRIBUTION_LABELS[key as keyof typeof ATTRIBUTION_LABELS]);

/** The first marketing touch the CRM kept for this person: the channel it placed them in, the campaign and UTMs, and any ad click ID. Quiet when nothing was kept. */
export function HowTheyCameIn({ prospect: p }: { prospect: ProspectDetail }) {
  const touch = (p.marketing_attribution ?? null) as Attribution | null;
  const channel = channelOf(touch);
  const facts = FACTS.filter((key) => touch?.[key]);
  if (!channel && !facts.length) return null;
  return (
    <section aria-label="How they came in" className="flex flex-col gap-1">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">How they came in</h2>
        {channel ? <span className="text-xs font-medium text-fg">{channel}</span> : null}
      </div>
      {facts.length ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          {facts.map((key) => (
            <div key={key} className="contents">
              <dt className="text-fg-muted">{labelOf(key)}</dt>
              <dd className="min-w-0 break-words text-fg">{touch?.[key]}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </section>
  );
}
