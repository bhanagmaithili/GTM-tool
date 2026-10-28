import { Link } from "react-router-dom";

import type { AeCard } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Card, CardBody, CardHeader, Tag, Tooltip } from "@/shared/ui";
import { FirstMeetingRows } from "./FirstMeetingRows";
import { MeasureList } from "./MeasureList";
import { Meter } from "./Meter";
import { percentText } from "./planFormat";

interface Props {
  card: AeCard;
  gates: number[];
  gateLine: number;
}

function Attainment({ label, booked, quota, percent, marks }: { label: string; booked: number; quota: number; percent: number | null; marks?: number[] }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span className="text-fg-muted">{label}</span>
        <span className="text-fg-muted tabular-nums">
          <span className="text-lg font-semibold text-fg">{money(booked, "USD")}</span> of {quota ? money(quota, "USD") : "no quota yet"} · {percentText(percent)}
        </span>
      </div>
      <Meter percent={percent} marks={marks} />
    </div>
  );
}

/** An AE's year: first-year ACV won against a ramp-aware quota, the gate's activity and pipeline targets, and first meetings to mark. */
export function AeScorecard({ card, gates, gateLine }: Props) {
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader
          title="First-year ACV won"
          actions={card.ramp ? <Tag color="blue">{card.ramp}</Tag> : card.gate ? <Tag color={card.gate >= 100 ? "green" : "amber"}>Past the {card.gate}% line</Tag> : null}
        />
        <CardBody className="flex flex-col gap-4">
          <Attainment label={card.quarter_label} booked={card.quarter_booked} quota={card.quarter_quota} percent={card.quarter_attainment ?? null} />
          <Attainment label={card.year_label} booked={card.year_booked} quota={card.year_quota} percent={card.year_attainment ?? null} marks={gates} />
          {card.next_gate ? <p className="text-xs text-fg-muted">Next line: {card.next_gate}% of the year&apos;s quota.</p> : null}
        </CardBody>
      </Card>

      {card.waiting.length ? (
        <Card>
          <CardHeader title="First meetings waiting on your call" actions={<Tag color="amber">{card.waiting.length}</Tag>} />
          <CardBody>
            <FirstMeetingRows meetings={card.waiting} who="sdr" empty="" />
          </CardBody>
        </Card>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title={`Activity · ${card.month_label}`}
            actions={
              <Tooltip content={`The quarterly bonus and accelerators need ${gateLine}% of the activity targets and both pipeline targets.`}>
                <span>
                  <Tag color={card.gate_met ? "green" : "amber"} dot>
                    {card.gate_met ? "Gate met" : "Gate not met yet"}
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
          <CardHeader title="Pipeline" />
          <CardBody>
            <MeasureList measures={card.pipeline} line={100} />
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title={`Won in ${card.year_label}`} />
        <CardBody>
          {card.won.length ? (
            <ul className="flex flex-col divide-y divide-line-subtle">
              {card.won.map((deal) => (
                <li key={deal.id} className="flex items-center gap-3 py-2 text-sm">
                  <Link to={`/deals/${deal.id}`} className="min-w-0 flex-1 truncate font-medium text-fg hover:underline">
                    {deal.name}
                  </Link>
                  {deal.founder_role === "closed" ? (
                    <Tooltip content="The CEO closed this deal himself, so it earns no quota credit.">
                      <span>
                        <Tag>No quota credit</Tag>
                      </span>
                    </Tooltip>
                  ) : null}
                  <span className="text-fg-muted">{deal.won_on ? formatDay(deal.won_on) : ""}</span>
                  <span className="w-24 text-right font-medium text-fg tabular-nums">{money(deal.acv_usd, "USD")}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="py-3 text-sm text-fg-muted">Nothing won yet this year.</p>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
