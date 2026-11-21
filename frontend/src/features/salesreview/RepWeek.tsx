import { answeredLabel } from "@/features/analytics/answered";
import { keepPreviousData } from "@tanstack/react-query";
import { useState } from "react";

import { useGetAnalyticsActivity } from "@/shared/api/generated/analytics/analytics";
import type { RepActivity, RepTarget } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import {
  ActivitySheet,
  type ActivityDrill,
} from "@/features/analytics/ActivitySheet";
import {
  NumberTable,
  type Column,
} from "@/features/analytics/journey/NumberTable";
import {
  bookedSub,
  NO_MEETINGS,
  OutreachMeetingsSheet,
  periodSub,
  type MeetingDrill,
} from "@/features/analytics/journey/OutreachMeetingsSheet";
import type { AnalyticsScope } from "@/features/analytics/useAnalyticsScope";

type Open = (
  row: RepActivity,
  metric: ActivityDrill["metric"],
  title: string,
) => void;

const rate = (row: RepActivity) =>
  row.calls ? Math.round((100 * row.connected) / row.calls) : null;

function columns(
  open: Open,
  targets: Map<string, RepTarget>,
  openMeetings: (row: RepActivity, column: MeetingDrill["column"]) => void,
): Column<RepActivity>[] {
  return [
    {
      key: "calls",
      label: "Calls dialed",
      hint: "Calls logged, one per call, leaving out calls on deals past the demo. The same count as Analytics.",
      value: (r) => r.calls,
      open: (r) => open(r, "calls", "Calls"),
    },
    {
      key: "connected",
      label: "Connected",
      hint: "Calls that connected.",
      value: (r) => r.connected,
      open: (r) => open(r, "connected_calls", "Connected calls"),
    },
    {
      key: "rate",
      label: "Connect rate",
      hint: "Connected over dialed.",
      value: (r) => (rate(r) === null ? null : `${rate(r)}%`),
      noTotal: true,
    },
    {
      key: "emails",
      label: "Emails sent",
      hint: "Emails sent, each once, from Gmail. Imported history is left out.",
      value: (r) => r.emails,
      open: (r) => open(r, "emails", "Emails"),
    },
    {
      key: "replies",
      label: "Email replies",
      hint: "Different people who emailed back.",
      value: (r) => r.email_replies ?? 0,
      open: (r) => open(r, "email_replies", "Email replies"),
    },
    {
      key: "linkedin",
      label: "LinkedIn sent",
      hint: "LinkedIn touches: connects and messages. In-mails are logged by hand and count here only when logged.",
      value: (r) => r.linkedin,
      sub: (r) => (r.accepted ? `${formatNumber(r.accepted)} accepted` : ""),
      open: (r) => open(r, "linkedin_reachouts", "LinkedIn"),
    },
    {
      key: "li-replies",
      label: "LinkedIn replies",
      hint: "Not recorded yet: Watchtower will record replies it matches to a prospect, and they will count here and as conversations.",
      value: () => null,
      noTotal: true,
    },
    {
      key: "conversations",
      label: "Conversations",
      hint: "Different people whose call connected or who replied by email (LinkedIn replies join once they are recorded). Positive and negative are their latest outcome.",
      value: (r) => r.responded,
      sub: (r) => (r.responded ? answeredLabel(r.responded, r.positive, r.negative) : ""),
    },
    {
      key: "meetings_booked",
      label: "Meetings booked",
      hint: "First meetings from outreach booked (created) in the window: no open deal at the account when it was booked, and an outbound step reached someone there in the 60 days before. Deal meetings are not counted.",
      value: (r) => (r.outreach ?? NO_MEETINGS).booked ?? 0,
      sub: (r) => bookedSub(r.outreach ?? NO_MEETINGS),
      open: (r) => openMeetings(r, "booked"),
    },
    {
      key: "meetings_in_period",
      label: "Meetings in period",
      hint: "The same first meetings whose meeting date is inside the window, with how many were held, no-shows or rescheduled. A meeting still ahead is none of these yet.",
      value: (r) => (r.outreach ?? NO_MEETINGS).in_period ?? 0,
      sub: (r) => periodSub(r.outreach ?? NO_MEETINGS),
      open: (r) => openMeetings(r, "in_period"),
    },
    {
      key: "target",
      label: "Qualified meetings",
      hint: "Qualified first meetings against the Sales Plan's target: the monthly target over four, rounded up, for a week.",
      value: (r) => {
        const target = targets.get(r.id);
        return target
          ? target.count !== null && target.count !== undefined
            ? `${target.count} of ${target.target}`
            : `${target.target} a ${target.per}`
          : null;
      },
      noTotal: true,
    },
  ];
}

/** Section 1: what each rep did in the window. The numbers are Analytics' own for the same dates, and each opens the same list. */
export function RepWeek({
  from,
  to,
  targets,
}: {
  from: string;
  to: string;
  targets: RepTarget[];
}) {
  const scope: AnalyticsScope = { windowDays: 7, from, to, reps: [], geo: [] };
  const activity = useGetAnalyticsActivity(
    { from_date: from, to_date: to },
    { query: { placeholderData: keepPreviousData } },
  );
  const [drill, setDrill] = useState<ActivityDrill | null>(null);
  const [meetingDrill, setMeetingDrill] = useState<MeetingDrill | null>(null);
  if (activity.isLoading) return <Skeleton className="h-64" />;
  if (activity.error || !activity.data)
    return <ErrorState title="Couldn't load the reps' activity" />;
  const open: Open = (row, metric, title) =>
    setDrill({ metric, repId: row.id, repName: row.name, title });
  const byUser = new Map(targets.map((target) => [target.user_id, target]));
  const cols = columns(open, byUser, (row, column) => setMeetingDrill({ repId: row.id, repName: row.name, column, counts: row.outreach ?? NO_MEETINGS }));
  const block = (title: string, rows: RepActivity[]) =>
    rows.length ? (
      <Card className="min-w-0" aria-label={title}>
        <CardHeader title={title} />
        <NumberTable
          rows={rows}
          columns={cols}
          first={{
            label: title === "SDRs" ? "SDR" : "AE",
            value: (r) => r.name,
          }}
          rowKey={(r) => r.id}
          total
        />
      </Card>
    ) : null;
  const { aes, sdrs } = activity.data;
  return (
    <div className="flex flex-col gap-4" data-tour="review-reps">
      {block("AEs", aes)}
      {block("SDRs", sdrs)}
      {meetingDrill ? <OutreachMeetingsSheet drill={meetingDrill} scope={scope} onClose={() => setMeetingDrill(null)} /> : null}
      {drill ? (
        <ActivitySheet
          drill={drill}
          scope={scope}
          onClose={() => setDrill(null)}
        />
      ) : null}
    </div>
  );
}
