import { CalendarDays } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetAccountMeetings } from "@/shared/api/generated/accounts/accounts";
import { useGetDealMeetings } from "@/shared/api/generated/deals/deals";
import { useGetMeetingOptions } from "@/shared/api/generated/meetings/meetings";
import type { RecordMeeting, RecordMeetings as Meetings } from "@/shared/api/generated/model";
import { useGetProspectMeetings } from "@/shared/api/generated/prospects/prospects";
import { formatNumber } from "@/shared/lib/format";
import { EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { AttendeeAvatars } from "./MeetingBits";
import { dayLabel, timeOf } from "./meetingTime";
import { PastMeetingCard } from "./PastMeetingCard";

type Scope = "account" | "deal" | "prospect";

function Upcoming({ meeting: m, now }: { meeting: RecordMeeting; now: Date }) {
  const theirs = m.attendees.filter((a) => !a.internal);
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
      <span className="w-32 shrink-0 text-fg-muted">{m.scheduled_at ? `${dayLabel(m.scheduled_at, now)}, ${timeOf(m.scheduled_at)}` : "No date yet"}</span>
      <Link to={`/meetings/${m.id}`} className="min-w-0 truncate font-medium text-fg hover:underline">
        {m.title}
      </Link>
      <AttendeeAvatars people={theirs.slice(0, 4)} total={theirs.length} />
      <span className="ml-auto">
        {m.prepared ? (
          <Tag color="green" dot>
            Prep ready
          </Tag>
        ) : (
          <Link to={`/meetings/${m.id}`} className="text-xs font-medium text-accent hover:underline">
            Prepare
          </Link>
        )}
      </span>
    </li>
  );
}

interface ViewProps {
  data: Meetings | undefined;
  loading: boolean;
  failed: boolean;
  scope: Scope;
  now?: Date;
}

/** A record's meetings: what's coming up, then what happened at each call, newest first. */
export function MeetingsView({ data, loading, failed, scope, now = new Date() }: ViewProps) {
  const { data: options } = useGetMeetingOptions({ query: { staleTime: 5 * 60_000 } });
  if (loading) return <Skeleton className="h-64" />;
  if (failed || !data) return <ErrorState title="The meetings didn't load" description="Try again in a moment." />;
  if (!data.upcoming.length && !data.past.length) {
    return <EmptyState icon={CalendarDays} title="No meetings yet" description="Meetings from the calendar, and the calls tl;dv records, show up here." />;
  }
  const recorded = data.past.filter((m) => m.recording_id).length;
  return (
    <div className="flex flex-col gap-6">
      {data.upcoming.length ? (
        <section>
          <h3 className="mb-1 text-xs font-medium text-fg-muted">Coming up</h3>
          <ul className="divide-y divide-line-subtle">
            {data.upcoming.map((m) => (
              <Upcoming key={m.id} meeting={m} now={now} />
            ))}
          </ul>
        </section>
      ) : null}
      {data.past.length ? (
        <section>
          <h3 className="mb-2 text-xs font-medium text-fg-muted">
            What happened{" "}
            <span className="font-normal text-fg-subtle">
              · {formatNumber(data.past.length)} {data.past.length === 1 ? "meeting" : "meetings"}, {formatNumber(recorded)} recorded by tl;dv
            </span>
          </h3>
          <ul className="flex flex-col gap-3">
            {data.past.map((m) => (
              <PastMeetingCard key={m.id} meeting={m} types={options?.types} outcomes={options?.outcomes} scope={scope} />
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

export function AccountMeetings({ accountId }: { accountId: string }) {
  const query = useGetAccountMeetings(accountId);
  return <MeetingsView data={query.data} loading={query.isLoading} failed={query.isError} scope="account" />;
}

export function DealMeetings({ dealId }: { dealId: string }) {
  const query = useGetDealMeetings(dealId);
  return <MeetingsView data={query.data} loading={query.isLoading} failed={query.isError} scope="deal" />;
}

export function ProspectMeetings({ prospectId }: { prospectId: string }) {
  const query = useGetProspectMeetings(prospectId);
  return <MeetingsView data={query.data} loading={query.isLoading} failed={query.isError} scope="prospect" />;
}
