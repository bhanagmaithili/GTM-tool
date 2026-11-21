import { keepPreviousData } from "@tanstack/react-query";
import { Briefcase, Headset, UserRound } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { useGetAnalyticsActivity } from "@/shared/api/generated/analytics/analytics";
import type { RepActivity } from "@/shared/api/generated/model";
import type { ActivityMetric } from "@/shared/api/legacyDrilldowns";
import { cn } from "@/shared/lib/cn";
import { Card, CardHeader, ErrorState } from "@/shared/ui";
import { StillLoading } from "../StillLoading";
import { ActivitySheet, type ActivityDrill } from "../ActivitySheet";
import { answeredLabel } from "../answered";
import { goalSub, goalTone } from "./GoalPercent";
import { bookedSub, NO_MEETINGS, OutreachMeetingsSheet, periodSub, type MeetingDrill } from "./OutreachMeetingsSheet";
import { ActivityKindSheet, type KindDrill } from "./ActivityKindSheet";
import { scopeLabel, scopeRange, v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CampaignCard } from "./CampaignCard";
import { drillLinkFor } from "./drillFilter";
import { CardTitle } from "./CardTitle";
import { NumberTable, type Column } from "./NumberTable";
import { many, share } from "./share";
import { TeamLine } from "./TeamLine";
import { UnassignedTouchesSheet } from "./UnassignedTouchesSheet";

const BY_HAND = "Touches the rep logged or marked sent themselves. By hand: nothing checks them, they have no target, and they are never added into calls, emails or LinkedIn.";
type Open = (row: RepActivity, metric: ActivityMetric, title: string) => void;
type OpenKind = (row: RepActivity, drill: Omit<KindDrill, "repId" | "repName">) => void;

/** Whose deals a person's number counts: an AE's own, an SDR's sourced, anyone else's either. */
function dealList(row: RepActivity, ae: ActivityMetric, sdr: ActivityMetric, either: ActivityMetric): ActivityMetric {
  return row.role === "ae" ? ae : row.role === "sdr" ? sdr : either;
}

function columns(open: Open, openKind: OpenKind, ae: boolean, others = false, accounts?: (row: RepActivity) => void, openMeetings?: (row: RepActivity, column: MeetingDrill["column"]) => void): Column<RepActivity>[] {
  return [
    { key: "accounts_touched", label: "Accounts touched", hint: "Different accounts they sent something to in the period: an email, a call dial, a LinkedIn connect or message. Replies don't count. Not People reached, which counts people.", value: (r) => r.accounts_touched ?? 0, open: accounts },
    { key: "reached", label: "People reached", hint: "Different people they reached with any kind of touch: a call, an email, LinkedIn, WhatsApp, iMessage or a video pitch.", value: (r) => r.reached },
    { key: "calls", channel: "call", label: "Calls", hint: "Calls logged, one per call, leaving out calls on deals past the demo. Connected is what the rep logged: talk time isn't recorded.", value: (r) => r.calls, sub: (r) => share(r.connected, r.calls, "connected"), open: (r) => openKind(r, { kind: "calls", title: "Calls" }) },
    { key: "connected", channel: "call", label: "Calls connected", hint: "The calls above that connected.", value: (r) => r.connected, open: (r) => openKind(r, { kind: "calls", title: "Connected calls", connected: true }) },
    { key: "call_positive", channel: "call", label: "+ve Response", hint: "Of the people whose call connected, those whose latest connected call ended positive: demo booked, interested, meeting confirmed. By the call's own outcome.", value: (r) => r.call_positive ?? 0, open: (r) => openKind(r, { kind: "calls", title: "Positive connected calls", connected: true, tone: "positive" }) },
    { key: "call_negative", channel: "call", label: "-ve Response", hint: "Of the people whose call connected, those whose latest connected call ended negative: not interested, poor fit, do not contact.", value: (r) => r.call_negative ?? 0, open: (r) => openKind(r, { kind: "calls", title: "Negative connected calls", connected: true, tone: "negative" }) },
    { key: "call_other", channel: "call", label: "Other", hint: "The rest of the people whose call connected: callback, gatekeeper, referral, redirected.", value: (r) => Math.max((r.responded_calls ?? 0) - (r.call_positive ?? 0) - (r.call_negative ?? 0), 0) },
    { key: "emails", channel: "email", label: "Emails sent", hint: "Emails sent, each once. Imported history is left out.", value: (r) => r.emails, open: (r) => openKind(r, { kind: "emails", title: "Emails sent" }) },
    { key: "email_bounced", channel: "email", label: "Emails bounced", hint: "Campaign emails of theirs that bounced in the period.", value: (r) => r.email_bounced ?? 0, open: (r) => openKind(r, { kind: "email_bounced", title: "Emails bounced" }) },
    { key: "email_replies", channel: "email", label: "Email replies", hint: "Different people who emailed back.", value: (r) => r.email_replies ?? 0, open: (r) => openKind(r, { kind: "email_replies", title: "Email replies" }) },
    { key: "email_positive", channel: "email", label: "Replies positive", hint: "Of the people who emailed back, those whose latest outcome is positive.", value: (r) => r.email_positive ?? 0, open: (r) => openKind(r, { kind: "email_replies", title: "Positive email replies", tone: "positive" }) },
    { key: "email_negative", channel: "email", label: "Replies negative", hint: "Of the people who emailed back, those whose latest outcome is a no or an opt-out.", value: (r) => r.email_negative ?? 0, open: (r) => openKind(r, { kind: "email_replies", title: "Negative email replies", tone: "negative" }) },
    { key: "connects", channel: "linkedin", label: "LinkedIn connects", hint: "Connection requests sent: confirmed by Watchtower or marked sent by the rep. The same number My numbers shows.", value: (r) => r.linkedin_connects ?? 0, open: (r) => openKind(r, { kind: "linkedin_connects", title: "LinkedIn connection requests" }) },
    { key: "accepted", channel: "linkedin", label: "Connects accepted", hint: "Requests the person accepted, from Watchtower's view of the rep's link with them. The same rule as the campaign funnel.", value: (r) => r.accepted ?? 0, open: (r) => openKind(r, { kind: "linkedin_accepted", title: "Accepted connection requests" }) },
    { key: "messages", channel: "linkedin", label: "LinkedIn messages", hint: "LinkedIn messages sent, same sources. Click for the log with what was written. Replies that came in are not counted here: they are in LinkedIn replies.", value: (r) => r.linkedin_messages ?? 0, open: (r) => openKind(r, { kind: "linkedin_messages", title: "LinkedIn messages" }) },
    { key: "linkedin_replies", channel: "linkedin", label: "LinkedIn replies", hint: "Different people who wrote back on LinkedIn.", value: (r) => r.linkedin_replies ?? 0, open: (r) => openKind(r, { kind: "linkedin_replies", title: "LinkedIn replies" }) },
    { key: "linkedin_positive", channel: "linkedin", label: "LinkedIn positive", hint: "Of the people who wrote back on LinkedIn, those whose latest outcome is positive.", value: (r) => r.linkedin_positive ?? 0, open: (r) => openKind(r, { kind: "linkedin_replies", title: "Positive LinkedIn replies", tone: "positive" }) },
    { key: "linkedin_negative", channel: "linkedin", label: "LinkedIn negative", hint: "Of the people who wrote back on LinkedIn, those whose latest outcome is a no or an opt-out.", value: (r) => r.linkedin_negative ?? 0, open: (r) => openKind(r, { kind: "linkedin_replies", title: "Negative LinkedIn replies", tone: "negative" }) },
    { key: "voicemails", label: "Voicemails left", hint: "Calls logged with the outcome Left a voicemail. They are also counted in Calls.", value: (r) => r.voicemails ?? 0 },
    { key: "whatsapp", label: "WhatsApp", hint: BY_HAND, value: (r) => r.whatsapp ?? 0 },
    { key: "imessage", label: "iMessage", hint: BY_HAND, value: (r) => r.imessage ?? 0 },
    { key: "video_pitch", label: "Video pitch", hint: BY_HAND, value: (r) => r.video_pitch ?? 0 },
    { key: "responded", label: "Responded", hint: "Different people whose call connected, who emailed back or who wrote back on LinkedIn, each once. Positive and negative are their latest outcome. Click for the people and what they said, by way of answering.", value: (r) => r.responded, sub: (r) => (r.responded ? answeredLabel(r.responded, r.positive, r.negative) : ""), open: (r) => openKind(r, { kind: "responded", title: "Responded", row: r }) },
    ...(ae && !others ? [{ key: "new_meetings", label: "New meetings", hint: "Deals they own where the account reached Demo scheduled for the first time in the period, each once, on the day it got there. A repeat meeting, or a deal coming back to Demo scheduled, isn't new.", value: (r: RepActivity) => r.new_meetings, open: (r: RepActivity) => open(r, "ae_new_meetings", "New meetings") }] : []),
    { key: "meetings_booked", label: "Meetings booked", hint: "First meetings from outreach booked (created) in the period: no open deal at the account when it was booked, and an outbound step reached someone there in the 60 days before. Deal meetings are not counted. An AE gets the accounts they own, an SDR the meetings their outreach led to.", value: (r) => (r.outreach ?? NO_MEETINGS).booked ?? 0, sub: (r) => bookedSub(r.outreach ?? NO_MEETINGS), open: openMeetings ? (r) => openMeetings(r, "booked") : undefined },
    { key: "meetings_in_period", label: "Meetings in period", hint: "The same first meetings whose meeting date is inside the period, with what became of them: held, no-shows, rescheduled. A meeting still ahead is none of these yet.", value: (r) => (r.outreach ?? NO_MEETINGS).in_period ?? 0, sub: (r) => periodSub(r.outreach ?? NO_MEETINGS), open: openMeetings ? (r) => openMeetings(r, "in_period") : undefined },
    { key: "goal", label: "Goal %", hint: "Meetings booked over the goal for the period: 4 a week for an AE, 3 for an SDR, times the weeks in the period. Red under 50%, orange 50 to 75%, green above 75%; the percentage is always shown.", value: (r) => ((r.outreach ?? NO_MEETINGS).goal_percent === null || (r.outreach ?? NO_MEETINGS).goal_percent === undefined ? null : `${Math.round((r.outreach ?? NO_MEETINGS).goal_percent as number)}%`), sub: (r) => goalSub((r.outreach ?? NO_MEETINGS).booked, (r.outreach ?? NO_MEETINGS).goal_target), noTotal: true, tone: (r) => ((r.outreach ?? NO_MEETINGS).goal_percent === null || (r.outreach ?? NO_MEETINGS).goal_percent === undefined ? undefined : goalTone((r.outreach ?? NO_MEETINGS).goal_percent as number)) },
    { key: "demos", label: "Demos held", hint: others ? "Deals they own or sourced reaching Demo done in the period, each once." : ae ? "Deals they own reaching Demo done in the period, each once." : "Deals they sourced reaching Demo done in the period, each once.", value: (r) => r.demos, open: (r) => open(r, dealList(r, "ae_demos_done", "demos_done", "either_demos_done"), "Demos held") },
    { key: "qualified", label: "Qualified", value: (r) => r.qualified, open: (r) => open(r, dealList(r, "ae_demos_converted", "demos_converted", "either_demos_converted"), "Qualified") },
    { key: "overdue", label: "Overdue tasks", value: (r) => r.overdue, alert: (r) => r.overdue > 10 },
    { key: "drafts", label: "Drafts waiting", hint: "Campaign drafts waiting for their approval.", value: (r) => r.drafts },
  ];
}

function Section({ icon, title, hint, children }: { icon: ReactNode; title: string; hint?: string; children: ReactNode }) {
  return (
    <Card className="min-w-0">
      <CardHeader title={<CardTitle icon={icon} hint={hint}>{title}</CardTitle>} />
      {children}
    </Card>
  );
}

/** What each SDR and AE did and what came back, then the campaigns. Everyone on the plan has a row, even at zero. */
export function ActivityView({ scope }: { scope: AnalyticsScope }) {
  const activity = useGetAnalyticsActivity(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  const [drill, setDrill] = useState<ActivityDrill | null>(null);
  const [kindDrill, setKindDrill] = useState<KindDrill | null>(null);
  const [unassignedOpen, setUnassignedOpen] = useState(false);
  const [meetingDrill, setMeetingDrill] = useState<MeetingDrill | null>(null);
  const navigate = useNavigate();
  if (activity.isLoading) return <StillLoading onRetry={() => void activity.refetch()} />;
  if (activity.error || !activity.data) return <ErrorState title="Couldn't load activity" />;
  const { sdrs, aes, others, no_rep: noRep, sdr_targets: targets, campaign, team } = activity.data;
  const sales = [...sdrs, ...aes, ...others].some((r) => r.outreach);  // Partnerships keeps its own meeting list
  const toMeetings = (row: RepActivity, column: MeetingDrill["column"]) => setMeetingDrill({ repId: row.id, repName: row.name, column, counts: row.outreach ?? NO_MEETINGS });
  const toAccounts = (row: RepActivity) => {
    const to = drillLinkFor("touched", row.id, scope, row.accounts_touched ?? 0);
    if (to) navigate(to);
  };
  const unassignedTouches = (noRep.unassigned_calls ?? 0) + (noRep.unassigned_emails ?? 0) + (noRep.unassigned_linkedin ?? 0);
  const open: Open = (row, metric, title) => setDrill({ metric, repId: row.id, repName: row.name, title });
  const openKind: OpenKind = (row, found) => setKindDrill({ ...found, repId: row.id, repName: row.name });
  const targetLine = [
    targets.emails_sent ? `${targets.emails_sent} emails` : "",

    targets.calls_connected ? `${targets.calls_connected} calls connected` : "",
  ].filter(Boolean).join(", ");
  return (
    <div data-tour="analytics-activity" className={cn("flex flex-col gap-5 transition-opacity", activity.isPlaceholderData && "opacity-60")}>
      <p className="text-xs text-fg-muted">Counting {[scopeLabel(scope), scopeRange(scope)].filter(Boolean).filter((part, i, all) => all.indexOf(part) === i).join(" · ")}. My numbers and Quota count the period they are set to: set them the same to compare.</p>
      {team ? (
        <TeamLine
          line={team} scope={scope}
          openKind={(found) => setKindDrill({ ...found, repId: "", repName: "Whole team", team: true })}
          openMeetings={() => (sales ? setMeetingDrill({ repId: "", repName: "Whole team", column: "booked", counts: NO_MEETINGS, team: true }) : setDrill({ metric: "meetings", repId: "", repName: "Whole team", title: "Meetings" }))}
        />
      ) : null}
      <Section icon={<Headset aria-hidden className="size-4 text-fg-muted" />} title="SDRs">
        <NumberTable rows={sdrs} columns={columns(open, openKind, false, false, toAccounts, toMeetings)} total rowKey={(r) => r.id} first={{ label: "SDR", value: (r) => r.name }} />
        {targetLine && scope.windowDays === 7 && !scope.from ? <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">Weekly targets: {targetLine}.</p> : null}
        <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">Meetings goal: {sdrs[0]?.outreach?.goal_per_week ?? 3} booked a week for each SDR; Goal % is meetings booked over the goal for the period's weeks.</p>
      </Section>
      <Section icon={<Briefcase aria-hidden className="size-4 text-fg-muted" />} title="AEs">
        <NumberTable rows={aes} columns={columns(open, openKind, true, false, toAccounts, toMeetings)} total rowKey={(r) => r.id} first={{ label: "AE", value: (r) => r.name }} />
        {aes.length ? <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">Meetings goal: {aes[0]?.outreach?.goal_per_week ?? 4} booked a week for each AE; Goal % is meetings booked over the goal for the period's weeks.</p> : null}
      </Section>
      <Section icon={<UserRound aria-hidden className="size-4 text-fg-muted" />} title="Also selling" hint="They hold deals or reached out but aren't on the sales plan, so the plan's measures don't apply.">
        <NumberTable rows={others} columns={columns(open, openKind, true, true, toAccounts, toMeetings)} rowKey={(r) => r.id} first={{ label: "Person", value: (r) => r.name }} emptyText="Nobody else in this period" />
        {noRep.emails || noRep.calls || noRep.linkedin ? (
          <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">
            No current rep: {many(noRep.emails, "email")}, {many(noRep.calls, "call")} and {many(noRep.linkedin, "LinkedIn touch", "LinkedIn touches")} from people who have left. They count in the team's work, not on anyone's row.
          </p>
        ) : null}
        {unassignedTouches ? (
          <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">
            Unassigned:{" "}
            <button type="button" className="text-fg underline" onClick={() => setUnassignedOpen(true)}>
              {many(unassignedTouches, "touch", "touches")}
            </button>{" "}
            ({many(noRep.unassigned_calls ?? 0, "call")}, {many(noRep.unassigned_emails ?? 0, "email")}, {many(noRep.unassigned_linkedin ?? 0, "LinkedIn touch", "LinkedIn touches")}) on accounts nobody owns or on people with no account. They count for nobody's row until the account has an owner.
          </p>
        ) : null}
        {noRep.meetings ? (
          <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">
            Unassigned:{" "}
            <button type="button" className="text-fg underline" onClick={() => setDrill({ metric: "unassigned_meetings", repId: "", repName: "Unassigned", title: "Unassigned meetings" })}>
              {many(noRep.meetings, "meeting")}
            </button>{" "}
            on accounts and deals nobody owns. A meeting counts for the deal's AE, else the account's AE, never for whoever was invited or owns the calendar, so these count for nobody's row until the account has an AE.
          </p>
        ) : null}
      </Section>
      <CampaignCard campaign={campaign} />
      {drill ? <ActivitySheet drill={drill} scope={scope} onClose={() => setDrill(null)} /> : null}
      {meetingDrill ? <OutreachMeetingsSheet drill={meetingDrill} scope={scope} onClose={() => setMeetingDrill(null)} /> : null}
      {kindDrill ? <ActivityKindSheet drill={kindDrill} scope={scope} onClose={() => setKindDrill(null)} /> : null}
      {unassignedOpen ? <UnassignedTouchesSheet scope={scope} onClose={() => setUnassignedOpen(false)} /> : null}
    </div>
  );
}
