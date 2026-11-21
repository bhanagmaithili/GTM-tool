import { answeredParts } from "@/features/analytics/answered";
import { keepPreviousData } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { useGetAnalyticsActivity } from "@/shared/api/generated/analytics/analytics";
import type { RepActivity } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import {
  ActivitySheet,
  type ActivityDrill,
} from "@/features/analytics/ActivitySheet";
import {
  ActivityKindSheet,
  type KindDrill,
} from "@/features/analytics/journey/ActivityKindSheet";
import { drillLinkFor, drillLink } from "@/features/analytics/journey/drillFilter";
import { goalSub, goalTone } from "@/features/analytics/journey/GoalPercent";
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
type OpenKind = (
  row: RepActivity,
  drill: Omit<KindDrill, "repId" | "repName">,
) => void;

/** "12 email · 3 LinkedIn · 4 calls": how the people who answered answered (a person who answered two ways is in each). */
const split = (r: RepActivity) =>
  `${formatNumber(r.email_replies ?? 0)} email · ${formatNumber(r.linkedin_replies ?? 0)} LinkedIn · ${formatNumber(r.responded_calls ?? 0)} calls`;

/** Positive and negative as the Activity page counts them, and Other counted directly (not responded minus the two). */
const answered = (r: RepActivity) => {
  const { positive, negative } = answeredParts(r.responded, r.positive, r.negative);
  return `${formatNumber(r.responded)} answered: ${positive} positive, ${negative} negative, ${r.other ?? 0} other`;
};

const rate = (row: RepActivity) =>
  row.calls ? Math.round((100 * row.connected) / row.calls) : null;

function columns(
  open: Open,
  openKind: OpenKind,
  touched: { open: (row: RepActivity) => void; team: number; openTeam: () => void },
  openMeetings: (row: RepActivity, column: MeetingDrill["column"]) => void,
): Column<RepActivity>[] {
  return [
    {
      key: "accounts-touched",
      label: "Accounts touched",
      hint: "Different accounts they sent something to in the period: an email, a call dial, a LinkedIn connect or message. Replies don't count. The same count as Analytics; the total is the team's own, so an account two reps touched counts once.",
      value: (r) => r.accounts_touched ?? 0,
      open: touched.open,
      total: { value: touched.team, open: touched.openTeam },
    },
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
      subOpen: (r) =>
        openKind(r, {
          kind: "linkedin_accepted",
          title: "Accepted connection requests",
        }),
      open: (r) => open(r, "linkedin_reachouts", "LinkedIn"),
    },
    {
      key: "li-replies",
      label: "LinkedIn replies",
      hint: "Different people who wrote back on LinkedIn (a reply the Watchtower monitor matched to them). They are counted in Responded too.",
      value: (r) => r.linkedin_replies ?? 0,
      open: (r) =>
        openKind(r, { kind: "linkedin_replies", title: "LinkedIn replies" }),
    },
    {
      key: "responded",
      label: "Responded",
      hint: "Different people whose call connected, who emailed back or who wrote back on LinkedIn, each once. Positive and negative are their latest outcome; Other is everyone else who answered. Click for the people, by way of answering.",
      value: (r) => r.responded,
      sub: (r) => (r.responded ? `${answered(r)} (${split(r)})` : ""),
      open: (r) =>
        openKind(r, { kind: "responded", title: "Responded", row: r }),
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
      key: "goal",
      label: "Goal %",
      hint: "Meetings booked over the goal for the period: 4 a week for an AE, 3 for an SDR, times the weeks in the period. Red under 50%, orange 50 to 75%, green above 75%; the percentage is always shown.",
      value: (r) => {
        const percent = (r.outreach ?? NO_MEETINGS).goal_percent;
        return percent === null || percent === undefined ? null : `${Math.round(percent)}%`;
      },
      sub: (r) => goalSub((r.outreach ?? NO_MEETINGS).booked, (r.outreach ?? NO_MEETINGS).goal_target),
      noTotal: true,
      tone: (r) => {
        const percent = (r.outreach ?? NO_MEETINGS).goal_percent;
        return percent === null || percent === undefined ? undefined : goalTone(percent);
      },
    },
  ];
}

/** Section 1: what each rep did in the window. The numbers are Analytics' own for the same dates, and each opens the same list. */
export function RepWeek({
  from,
  to,
  tz,
}: {
  from: string;
  to: string;
  /** The viewer's own time zone: the days are counted in it, here and in every list behind a number. */
  tz: string;
}) {
  const scope: AnalyticsScope = { windowDays: 7, from, to, reps: [], geo: [], tz };
  const navigate = useNavigate();
  const [kindDrill, setKindDrill] = useState<KindDrill | null>(null);
  const activity = useGetAnalyticsActivity(
    { from_date: from, to_date: to, tz },
    { query: { placeholderData: keepPreviousData } },
  );
  const [drill, setDrill] = useState<ActivityDrill | null>(null);
  const [meetingDrill, setMeetingDrill] = useState<MeetingDrill | null>(null);
  if (activity.isLoading) return <Skeleton className="h-64" />;
  if (activity.error || !activity.data)
    return <ErrorState title="Couldn't load the reps' activity" />;
  const open: Open = (row, metric, title) =>
    setDrill({ metric, repId: row.id, repName: row.name, title });
  const openKind: OpenKind = (row, found) =>
    setKindDrill({ ...found, repId: row.id, repName: row.name });
  const team = activity.data.team;
  const go = (to: string | undefined) => to && navigate(to);
  const cols = columns(open, openKind, {
    open: (row) =>
      go(drillLinkFor("touched", row.id, scope, row.accounts_touched ?? 0)),
    team: team?.accounts_touched ?? 0,
    openTeam: () =>
      go(drillLink("team_touched", scope, team?.accounts_touched ?? 0)),
  }, (row, column) => setMeetingDrill({ repId: row.id, repName: row.name, column, counts: row.outreach ?? NO_MEETINGS }));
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
      {kindDrill ? (
        <ActivityKindSheet
          drill={kindDrill}
          scope={scope}
          onClose={() => setKindDrill(null)}
        />
      ) : null}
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
