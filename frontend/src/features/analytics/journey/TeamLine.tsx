import { Users } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { TeamLine as TeamLineData } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader } from "@/shared/ui";
import type { AnalyticsScope } from "../useAnalyticsScope";
import type { KindDrill } from "./ActivityKindSheet";
import { CardTitle } from "./CardTitle";
import { answeredParts } from "../answered";
import { drillLink } from "./drillFilter";

type OpenKind = (drill: Omit<KindDrill, "repId" | "repName" | "team">) => void;

function Num({ n, onClick, to }: { n: number; onClick?: () => void; to?: string }): ReactNode {
  const text = formatNumber(n);
  if (!(n > 0)) return <span>{text}</span>;
  if (to) return <Link to={to} className="font-medium text-fg underline">{text}</Link>;
  return <button type="button" className="font-medium text-fg underline" onClick={onClick}>{text}</button>;
}

/** The whole team in one line, in funnel order. Every number opens the list it counts (the same lists as each rep's row, put together). */
export function TeamLine({ line, scope, openKind, openMeetings }: { line: TeamLineData; scope: AnalyticsScope; openKind: OpenKind; openMeetings: () => void }) {
  const k = (kind: KindDrill["kind"], title: string, extra: Partial<KindDrill> = {}) => () => openKind({ kind, title, ...extra });
  return (
    <Card data-testid="team-line">
      <CardHeader title={<CardTitle icon={<Users aria-hidden className="size-4 text-fg-muted" />} hint="Everyone on the team, people who have left and the touches nobody's number holds. A person two reps reached counts once. Each number opens its list.">The whole team</CardTitle>} />
      <p className="px-4 pb-4 text-sm leading-7 text-fg-muted">
        Touched <Num n={line.accounts_touched ?? 0} to={drillLink("team_touched", scope, line.accounts_touched ?? 0)} /> accounts; reached <Num n={line.reached} to={drillLink("team_people_reached", scope, line.reached)} /> people; <Num n={line.calls} onClick={k("calls", "Calls")} /> calls (<Num n={line.connected} onClick={k("calls", "Connected calls", { connected: true })} /> connected);{" "}
        <Num n={line.emails} onClick={k("emails", "Emails sent")} /> emails (<Num n={line.email_replies} onClick={k("email_replies", "Email replies")} /> answered: <Num n={line.email_positive} onClick={k("email_replies", "Positive email replies", { tone: "positive" })} /> positive,{" "}
        <Num n={line.email_negative} onClick={k("email_replies", "Negative email replies", { tone: "negative" })} /> negative, {answeredParts(line.email_replies, line.email_positive, line.email_negative).other} other); <Num n={line.linkedin_connects} onClick={k("linkedin_connects", "LinkedIn connects")} /> LinkedIn connects (<Num n={line.accepted} onClick={k("linkedin_accepted", "Connects accepted")} /> accepted);{" "}
        <Num n={line.linkedin_messages} onClick={k("linkedin_messages", "LinkedIn messages")} /> messages (<Num n={line.linkedin_replies} onClick={k("linkedin_replies", "LinkedIn replies")} /> answered: <Num n={line.linkedin_positive} onClick={k("linkedin_replies", "Positive LinkedIn replies", { tone: "positive" })} /> positive,{" "}
        <Num n={line.linkedin_negative} onClick={k("linkedin_replies", "Negative LinkedIn replies", { tone: "negative" })} /> negative, {answeredParts(line.linkedin_replies, line.linkedin_positive, line.linkedin_negative).other} other);{" "}
        <Num n={line.responded} onClick={k("responded", "Responded", { row: { ...line, positive: line.responded_positive, negative: line.responded_negative } })} /> answered: <Num n={line.responded_positive} to={drillLink("team_people_positive", scope, line.responded_positive)} /> positive, <Num n={line.responded_negative} to={drillLink("team_people_negative", scope, line.responded_negative)} /> negative, {answeredParts(line.responded, line.responded_positive, line.responded_negative).other} other;{" "}
        <Num n={line.meetings} onClick={openMeetings} /> meetings.
      </p>
    </Card>
  );
}
