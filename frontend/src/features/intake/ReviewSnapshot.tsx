import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetLeadReview, useGetLeadRouting } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { assignAccounts } from "@/shared/api/legacy";
import { useMe } from "@/shared/session/me";
import { Button, PersonPicker, Popover, PopoverContent, PopoverTrigger, Skeleton, toast } from "@/shared/ui";

const money = (value: number | null | undefined) => (value == null ? null : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value));
const tab = { target: "_blank", rel: "noopener noreferrer" } as const;

/** Fill an empty AE or SDR slot right here, by the same endpoint as the Hand-off list: lead approvers for Marketing Inbound accounts, admins for any account. */
function AssignPeople({ leadId, accountId, role, marketing, name }: { leadId: string; accountId: string; role: "ae" | "sdr"; marketing: boolean; name: string }) {
  const [open, setOpen] = useState(false);
  // The round-robin pick (or whoever else the routing rule names) for this lead, offered as one click; shown only when it is for this slot.
  const routing = useGetLeadRouting(leadId, undefined, { query: { staleTime: 30_000 } }).data;
  const suggested = routing?.assignee && routing.role === role ? routing.assignee : null;
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } }).data;
  const done = useState(false);
  const assign = async (userId: string | null) => {
    setOpen(false);
    try {
      await assignAccounts([accountId], role, userId, marketing ? "marketing" : undefined);
      toast.success(`${team?.find((m) => m.id === userId)?.name ?? "They"} now works ${name} as ${role.toUpperCase()}`, { description: "They get the usual assignment email." });
      done[1](true);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The account wasn't assigned");
    }
  };
  if (done[0]) return <span className="text-fg-muted">Assigned</span>;
  return (
    <>
    {suggested ? <Button size="sm" variant="secondary" title={routing?.detail ?? undefined} onClick={() => void assign(suggested.id)}>Assign {role.toUpperCase()}: {suggested.name} (suggested)</Button> : null}
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" variant="ghost">Assign {role.toUpperCase()}</Button>
      </PopoverTrigger>
      <PopoverContent className="w-60" align="end">
        <PersonPicker people={team} preferRole={role} onPick={(userId) => void assign(userId)} />
      </PopoverContent>
    </Popover>
    </>
  );
}

/** What the CRM already knows about the account and person a lead matches, so the person deciding sees the new signal against it. Read only. */
export function ReviewSnapshot({ lead }: { lead: InboundLead }) {
  const review = useGetLeadReview(lead.id);
  const { data: me } = useMe();
  if (review.isPending) return <Skeleton className="h-24 w-full" />;
  if (review.isError || !review.data) return <p className="text-sm text-fg-muted">The account details could not load. You can still decide.</p>;
  const { state, prospect, lead: says } = review.data;
  const may = Boolean(me && !me.view_only && (me.is_admin || state.account_marketing)); // the server decides again: approvers only reach Marketing Inbound accounts, admins any
  const missing = [...(state.owner ? [] : ["ae" as const]), ...(state.sdr ? [] : ["sdr" as const])];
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
        <dd className="flex flex-wrap items-center gap-x-2">
          <span>AE: {state.owner ?? "not assigned"}</span>
          <span>SDR: {state.sdr ?? "not assigned"}</span>
          {!may && state.account_id && missing.length ? <span className="text-fg-muted">Not assigned: ask an admin to assign people on this account.</span> : null}
          {may && state.account_id ? missing.map((role) => <AssignPeople key={role} leadId={lead.id} accountId={state.account_id as string} role={role} marketing={Boolean(state.account_marketing)} name={state.account_name ?? "the account"} />) : null}
        </dd>
        {review.data.last_touch_at ? (
          <>
            <dt className="text-fg-muted">Last touch</dt>
            <dd>{review.data.last_touch_kind}{review.data.last_touch_by ? ` by ${review.data.last_touch_by}` : ""}, {formatRelative(review.data.last_touch_at, new Date())}</dd>
          </>
        ) : null}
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
