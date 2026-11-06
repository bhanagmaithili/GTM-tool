import { Link } from "react-router-dom";

import { usePartnerAccountActivity, usePartnerAccountPeople } from "@/shared/api/generated/partner-accounts/partner-accounts";
import { formatRelative } from "@/shared/lib/format";
import { Card, CardHeader, EmptyState, Skeleton } from "@/shared/ui";

/** The people at a partner account, and the latest touches with them (spec 46.8: the same flows as Sales' account page, read-only here). */
export function PartnerPeople({ companyId }: { companyId: string }) {
  const people = usePartnerAccountPeople(companyId);
  const activity = usePartnerAccountActivity(companyId);
  return (
    <>
      <Card data-tour="partner-people">
        <CardHeader title={`People${people.data ? ` (${people.data.length})` : ""}`} />
        <div className="flex flex-col gap-2 p-4">
          {people.isLoading ? (
            <Skeleton className="h-16" />
          ) : people.data?.length ? (
            people.data.map((person) => (
              <Link key={person.id} to={`/partners/prospects/${person.id}`} className="flex items-center justify-between gap-2 text-sm hover:text-accent">
                <span className="min-w-0 truncate">
                  {person.name}
                  {person.title ? <span className="text-fg-muted"> · {person.title}</span> : null}
                </span>
                <span className="shrink-0 text-xs text-fg-muted">{person.last_contact_at ? formatRelative(person.last_contact_at) : (person.status ?? "").replace(/_/g, " ")}</span>
              </Link>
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
