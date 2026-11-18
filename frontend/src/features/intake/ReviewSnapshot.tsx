import { Link } from "react-router-dom";

import { useGetLeadReview } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Skeleton } from "@/shared/ui";

const money = (value: number | null | undefined) => (value == null ? null : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value));
const tab = { target: "_blank", rel: "noopener noreferrer" } as const;

/** What the CRM already knows about the account and person a lead matches, so the person deciding sees the new signal against it. Read only. */
export function ReviewSnapshot({ lead }: { lead: InboundLead }) {
  const review = useGetLeadReview(lead.id);
  if (review.isPending) return <Skeleton className="h-24 w-full" />;
  if (review.isError || !review.data) return <p className="text-sm text-fg-muted">The account details could not load. You can still decide.</p>;
  const { state, prospect, lead: says } = review.data;
  const people = [`AE: ${state.owner ?? "not assigned"}`, `SDR: ${state.sdr ?? "not assigned"}`];
  return (
    <section aria-label="What the CRM already knows" className="flex flex-col gap-2 rounded-md border border-line p-3 text-sm">
      <h3 className="font-medium">What the CRM already knows</h3>
      {state.blocker ? <p role="note" className="rounded-md bg-warning-soft px-2 py-1 text-fg">{state.blocker.words}</p> : null}
      <dl className="grid grid-cols-[7rem_1fr] gap-x-2 gap-y-1">
        {prospect ? (
          <>
            <dt className="text-fg-muted">Person</dt>
            <dd>
              {state.prospect_id ? <Link to={`/prospects/${state.prospect_id}`} {...tab} className="underline underline-offset-2">Open {prospect.name}</Link> : prospect.name}
              {[prospect.title, prospect.email].filter(Boolean).length ? ` · ${[prospect.title, prospect.email].filter(Boolean).join(" · ")}` : ""}
            </dd>
          </>
        ) : null}
        {state.account_id ? (
          <>
            <dt className="text-fg-muted">Account</dt>
            <dd>
              <Link to={`/accounts/${state.account_id}`} {...tab} className="underline underline-offset-2">Open {state.account_name}</Link> · {state.account_status_label ?? "No status"}
              {state.on_hold ? ` · on hold${state.hold_by ? ` (${state.hold_by})` : ""}` : ""}
            </dd>
          </>
        ) : null}
        <dt className="text-fg-muted">People</dt>
        <dd>{people.join(" · ")}</dd>
        {state.campaign ? (
          <>
            <dt className="text-fg-muted">In a campaign</dt>
            <dd>{state.campaign}{state.campaign_step ? `, step ${state.campaign_step}` : ""}{state.campaign_status ? ` (${state.campaign_status})` : ""}</dd>
          </>
        ) : null}
        {(state.deals ?? []).map((deal) => (
          <div key={deal.id} className="contents">
            <dt className="text-fg-muted">Deal</dt>
            <dd>
              <Link to={`/deals/${deal.id}`} {...tab} className="underline underline-offset-2">Open {deal.name}</Link> · {deal.stage_label}
              {money(deal.value) ? ` · ${money(deal.value)}` : ""}{deal.owner ? ` · owner ${deal.owner}` : ""}
              {deal.last_activity_at ? ` · last activity ${formatRelative(deal.last_activity_at, new Date())}` : ""}
            </dd>
          </div>
        ))}
      </dl>
      <div className="border-t border-line-subtle pt-2">
        <p className="text-fg-muted">What this lead says</p>
        <p>{[says.source, says.campaign, says.form].filter(Boolean).join(" · ") || "No source recorded"}</p>
        {says.message ? <p className="text-fg">“{says.message}”</p> : null}
      </div>
    </section>
  );
}
