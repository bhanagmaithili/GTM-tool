import { Link } from "react-router-dom";

import { useGetAnalyticsCampaignPeople } from "@/shared/api/generated/analytics/analytics";
import type { GetAnalyticsCampaignPeopleMeasure } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Dialog, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import {
  scopeLabel,
  v2Params,
  type AnalyticsScope,
} from "../useAnalyticsScope";

export interface PeopleDrill {
  sequenceId: string;
  campaign: string;
  measure: GetAnalyticsCampaignPeopleMeasure;
  /** Which row: a step, or a rep with a channel. */
  rowKey: string;
  rowLabel: string;
  title: string;
}

/** The people behind a number on the funnel: the same set the number counts. */
export function PeopleSheet({
  drill,
  scope,
  onClose,
}: {
  drill: PeopleDrill;
  scope: AnalyticsScope;
  onClose: () => void;
}) {
  const { data, isLoading, error } = useGetAnalyticsCampaignPeople(
    drill.sequenceId,
    { ...v2Params(scope), measure: drill.measure, key: drill.rowKey },
  );
  return (
    <Dialog
      open
      side="right"
      className="w-[min(40rem,100vw)]"
      onOpenChange={(open) => !open && onClose()}
      title={`${drill.title} · ${drill.rowLabel}`}
      description={
        isLoading
          ? "Loading…"
          : `${drill.campaign} · ${scopeLabel(scope)} · ${data?.total ?? 0}`
      }
    >
      {isLoading ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <ErrorState title="Couldn't load these people" />
      ) : !data?.people.length ? (
        <EmptyState
          title="Nobody here"
          description="No one behind this number for the current filters."
        />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {data.people.map((person) => (
            <li key={person.enrollment_id} className="py-2.5 text-sm">
              <p className="font-medium text-fg">
                <Link
                  to={`/prospects/${person.contact_id}`}
                  className="hover:underline"
                >
                  {person.name}
                </Link>
              </p>
              <p className="text-xs text-fg-muted">
                {[
                  person.designation,
                  person.account,
                  person.rep,
                  person.step,
                  person.at ? formatDay(person.at.slice(0, 10)) : null,
                  person.outcome,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {person.source || person.meeting_id ? (
                <p className="text-xs text-fg-muted">
                  {person.source ? `Came through ${person.source}` : null}
                  {person.reply_at
                    ? ` · replied ${formatDay(person.reply_at.slice(0, 10))}`
                    : null}
                  {person.meeting_id ? (
                    <>
                      {" · "}
                      <Link
                        to={`/meetings/${person.meeting_id}`}
                        className="hover:underline"
                      >
                        {person.meeting_at
                          ? `Meeting ${formatDay(person.meeting_at.slice(0, 10))}`
                          : "Meeting"}
                      </Link>
                    </>
                  ) : null}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
