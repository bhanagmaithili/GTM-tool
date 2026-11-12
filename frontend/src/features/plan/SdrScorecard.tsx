import type { SdrCard } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, Tag, Tooltip } from "@/shared/ui";
import { FirstMeetingRows } from "./FirstMeetingRows";
import { MeasureList } from "./MeasureList";
import { Meter } from "./Meter";
import { percentText } from "./planFormat";

interface Props {
  card: SdrCard;
  bands: number[];
  gateLine: number;
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-fg-muted">{label}</span>
      <span className="text-xl font-semibold tracking-tight text-fg tabular-nums">{value}</span>
      {hint ? <span className="text-xs text-fg-subtle">{hint}</span> : null}
    </div>
  );
}

/** An SDR's month: points against quota with the plan's lines, the pace, the activity gate, and the meetings behind it. */
export function SdrScorecard({ card, bands, gateLine }: Props) {
  const behind = card.points < card.expected_by_now;
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader
          title={`Points · ${card.month_label}`}
          actions={card.ramp ? <Tag color="blue">Ramp month</Tag> : card.band ? <Tag color={card.band >= 100 ? "green" : "amber"}>Past the {card.band}% line</Tag> : null}
        />
        <CardBody className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Points" value={`${formatNumber(card.points)} of ${formatNumber(card.quota)}`} hint={percentText(card.attainment)} />
            <Stat label="Meetings waiting on the AE" value={formatNumber(card.pending_meetings)} hint={card.pending_points ? `Worth ${formatNumber(card.pending_points)} points once marked qualified` : "Points are set when the AE picks the account's motion"} />
            <Stat label="On pace for today" value={formatNumber(Math.round(card.expected_by_now))} hint={behind ? "You're behind pace" : "You're on pace"} />
            <Stat label={`Quarter · ${card.quarter_label}`} value={`${formatNumber(card.quarter_points)} of ${formatNumber(card.quarter_quota)}`} hint={percentText(card.quarter_attainment)} />
          </div>
          <div className="flex flex-col gap-1">
            <Meter percent={card.attainment} marks={bands} />
            <div className="flex justify-between text-xs text-fg-subtle">
              {bands.map((band) => (
                <span key={band}>{band}%</span>
              ))}
            </div>
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Activity this month"
          actions={
            <Tooltip content={`The month counts once you reach ${gateLine}% of the activity targets.`}>
              <span>
                <Tag color={card.gate_met ? "green" : "amber"} dot>
                  {card.gate_met ? "Gate met" : `Below the ${gateLine}% gate`}
                </Tag>
              </span>
            </Tooltip>
          }
        />
        <CardBody>
          <MeasureList measures={card.activity} line={gateLine} />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="First meetings this month" />
        <CardBody>
          <FirstMeetingRows meetings={card.meetings} who="ae" empty="No first meetings held yet this month." />
        </CardBody>
      </Card>
    </div>
  );
}
