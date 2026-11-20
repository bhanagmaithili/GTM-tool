import type { ReactNode } from "react";

import type { SdrCard } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { FigureLink } from "@/features/plan/FigureLink";
import { FirstMeetingRows } from "@/features/plan/FirstMeetingRows";
import { rowsBelowGate } from "@/features/plan/gateRows";
import { quotaWindow } from "@/features/plan/quotaWindow";
import { MeasureList } from "@/features/plan/MeasureList";
import { Meter } from "@/features/plan/Meter";
import { meetingsLink } from "@/features/plan/planFilter";
import { percentText } from "@/features/plan/planFormat";
import { Card, CardBody, CardHeader, Tag, Tooltip } from "@/shared/ui";

const NOTES: Record<string, string> = {
  touches: "Counted from what is logged in the CRM: emails sent, calls and LinkedIn touches.",
  dials: "Counted from the calls logged in the CRM.",
};

function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-fg-muted">{label}</span>
      <span className="text-xl font-semibold tracking-tight text-fg tabular-nums">{value}</span>
      {hint ? <span className="text-xs text-fg-subtle">{hint}</span> : null}
    </div>
  );
}

/** An SDR's closures (points from qualified meetings) and activity for the month or the quarter, side by side. */
export function SdrQuota({ card, bands, gateLine, userId }: { card: SdrCard; bands: number[]; gateLine: number; userId: string }) {
  const quarter = card.period === "quarter";
  const points = quarter ? card.quarter_points : card.points;
  const quota = quarter ? card.quarter_quota : card.quota;
  const attainment = quarter ? card.quarter_attainment : card.attainment;
  const label = quarter ? card.quarter_label : card.month_label;
  const behind = !quarter && card.points < card.expected_by_now;
  const period = quarter ? "quarter" : "month";
  const waiting = quarter ? card.quarter_pending_meetings : card.pending_meetings;
  const pending = quarter ? card.quarter_pending_points : card.pending_points;
  const activityLink = (kind: string) => `/sales-analytics/quota?list=${kind}&person=${userId}&period=${period}`;
  const below = rowsBelowGate(card.activity, gateLine);
  // These three come from the Activity tab's own pass, over this card's dates; the Activity tab counts whatever period it is set to, so the two only match when set the same.
  const counted = `Counted ${quotaWindow(card.period === "quarter" ? "quarter" : "month", card.month_label, card.quarter_label)}. The Activity tab counts the period it is set to: set it to these dates to compare.`;
  const partNotes = { emails: counted, linkedin: counted, responded: counted };
  const links = { touches: activityLink("touches"), dials: activityLink("dials"), emails: activityLink("emails"), linkedin: activityLink("linkedin"), responded: activityLink("responded"), qualified_meetings: meetingsLink("counted", userId, period) };
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader title={`Closures: points · ${label}`} actions={card.ramp ? <Tag color="blue">Ramp month</Tag> : null} />
        <CardBody className="flex flex-col gap-4" data-tour="quota-closures">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat
              label="Points"
              value={
                <FigureLink to={meetingsLink("counted", userId, period)} count={points}>
                  {formatNumber(points)} of {formatNumber(quota)}
                </FigureLink>
              }
              hint={percentText(attainment)}
            />
            <Stat
              label="First meetings waiting on the AE's call"
              value={
                <FigureLink to={meetingsLink("pending", userId, period)} count={waiting}>
                  {formatNumber(waiting)}
                </FigureLink>
              }
              hint={pending ? `Worth ${formatNumber(pending)} point${pending === 1 ? "" : "s"} once marked qualified` : "Points are set when the AE picks the account's motion"}
            />
            {quarter ? null : <Stat label="On pace for today" value={formatNumber(Math.round(card.expected_by_now))} hint={behind ? "Behind pace" : "On pace"} />}
            <Stat label={quarter ? `Month · ${card.month_label}` : `Quarter · ${card.quarter_label}`} value={
                <FigureLink to={meetingsLink("counted", userId, quarter ? "month" : "quarter")} count={quarter ? card.points : card.quarter_points}>
                  {quarter ? `${formatNumber(card.points)} of ${formatNumber(card.quota)}` : `${formatNumber(card.quarter_points)} of ${formatNumber(card.quarter_quota)}`}
                </FigureLink>
              } hint={percentText(quarter ? card.attainment : card.quarter_attainment)} />
          </div>
          <div className="flex flex-col gap-1">
            <Meter percent={attainment} marks={quarter ? undefined : bands} />
            {quarter ? null : (
              <div className="flex justify-between text-xs text-fg-subtle">
                {bands.map((band) => (
                  <span key={band}>{band}%</span>
                ))}
              </div>
            )}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title={`Activity · ${label}`}
          actions={
            <Tooltip content={`Each month counts for pay once you reach ${gateLine}% of every activity target.`}>
              <span>
                <Tag color={card.gate_met ? "green" : "amber"} dot>
                  {card.gate_met ? "Gate met" : below ? `Below the ${gateLine}% gate: ${below}` : `Below the ${gateLine}% gate`}
                </Tag>
              </span>
            </Tooltip>
          }
        />
        <CardBody data-tour="quota-activity">
          <MeasureList measures={card.activity} line={gateLine} notes={{ ...NOTES, ...partNotes }} links={links} />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={`First meetings · ${label}`} />
        <CardBody>
          <FirstMeetingRows meetings={card.meetings} who="ae" empty="No first meetings held yet." />
        </CardBody>
      </Card>
    </div>
  );
}
