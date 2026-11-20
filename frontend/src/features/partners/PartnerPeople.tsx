import { Link } from "react-router-dom";

import { usePartnerAccountActivity, usePartnerAccountPeople } from "@/shared/api/generated/partner-accounts/partner-accounts";
import { canLogCall } from "@/features/prospects/access";
import { ReachCell, type ReachPerson } from "@/features/prospects/ReachCell";
import { useReach } from "@/features/reach/reach";
import { CampaignLine } from "@/features/timeline/CampaignLine";
import type { PartnerContact } from "@/shared/api/generated/model";
import { useGetCampaignTimeline } from "@/shared/api/generated/timeline/timeline";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { Card, CardHeader, EmptyState, Skeleton } from "@/shared/ui";

/** A partner contact in the shape the Sales reach icons read. */
const reachOf = (c: PartnerContact): ReachPerson => ({
  id: c.id,
  name: c.name,
  email: c.email ?? null,
  email_grade: c.email_grade ?? null,
  email_status: c.email_status ?? "unknown",
  email_sendable: c.email_sendable ?? false,
  do_not_contact: c.do_not_contact ?? false,
  linkedin_url: c.linkedin_url ?? null,
  phone: c.phone ?? null,
  phone_type: c.phone_type ?? null,
  phone_status: c.phone_status ?? "unknown",
  timezone: c.timezone ?? null,
  timezone_source: (c.timezone_source ?? null) as ReachPerson["timezone_source"],
});

/** The people at a partner account, and the latest touches with them (spec 46.8: the same flows as Sales' account page, read-only here). */
export function PartnerPeople({ companyId }: { companyId: string }) {
  const people = usePartnerAccountPeople(companyId);
  const activity = usePartnerAccountActivity(companyId);
  // Which campaign each person is in and how far along, as Sales' People tab says it (20 Nov 2026). Read beside the list, so the list never waits on it.
  const timeline = useGetCampaignTimeline({ account_id: companyId });
  const campaigns = new Map((timeline.data?.rows ?? []).map((row) => [row.prospect_id, row.campaigns ?? []]));
  const { data: me } = useMe();
  const reach = useReach();
  const now = useNow();
  const canCall = canLogCall(me, { owner: null, sdr: null });
  return (
    <>
      <Card data-tour="partner-people">
        <CardHeader title={`People${people.data ? ` (${people.data.length})` : ""}`} />
        <div className="flex flex-col gap-2 p-4">
          {people.isLoading ? (
            <Skeleton className="h-16" />
          ) : people.data?.length ? (
            people.data.map((person) => (
              <div key={person.id} className="flex items-center justify-between gap-2 text-sm">
                <span className="flex min-w-0 flex-col">
                  <Link to={`/partners/prospects/${person.id}`} className="min-w-0 truncate hover:text-accent">
                    {person.name}
                    {person.title ? <span className="text-fg-muted"> · {person.title}</span> : null}
                  </Link>
                  {(campaigns.get(person.id) ?? []).map((campaign) => (
                    <CampaignLine key={campaign.enrollment_id} campaign={campaign} />
                  ))}
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  <ReachCell p={reachOf(person)} now={now} onCall={canCall ? (p) => reach.call({ prospectId: p.id, phone: p.phone, dialOnOpen: true }) : undefined} />
                  <span className="text-xs text-fg-muted">{person.last_contact_at ? formatRelative(person.last_contact_at) : (person.status ?? "").replace(/_/g, " ")}</span>
                </span>
              </div>
            ))
          ) : (
            <EmptyState title="No people yet" description="Partner prospecting adds the practice and delivery heads here." />
          )}
        </div>
      </Card>
      <Card data-tour="partner-activity">
        <CardHeader title="Recent activity" />
        <div className="flex flex-col divide-y divide-line-subtle p-4">
          {activity.isLoading ? (
            <Skeleton className="h-16" />
          ) : activity.data?.length ? (
            activity.data.map((line, index) => (
              <div key={`${line.at}-${index}`} className="flex flex-col gap-0.5 py-2 first:pt-0 last:pb-0">
                <span className="text-xs text-fg-muted">
                  {formatRelative(line.at)} · {line.kind.replace(/_/g, " ")}
                  {line.person ? ` · ${line.person}` : ""}
                </span>
                <span className="text-sm break-words text-fg">{line.summary}</span>
              </div>
            ))
          ) : (
            <EmptyState title="Nothing yet" description="Emails, LinkedIn steps and calls with its people appear here." />
          )}
        </div>
      </Card>
    </>
  );
}
