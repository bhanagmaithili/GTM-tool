import { Link } from "react-router-dom";

import type { PlanSettings, Scorecard } from "@/shared/api/generated/model";
import { useTeamPlan } from "@/shared/api/generated/plan/plan";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { FirstMeetingRows } from "./FirstMeetingRows";
import { Meter } from "./Meter";
import { percentText } from "./planFormat";

function Row({ card, settings }: { card: Scorecard; settings: PlanSettings | undefined }) {
  const sdr = card.sdr;
  const ae = card.ae;
  const percent = sdr ? sdr.attainment : (ae?.year_attainment ?? null);
  const marks = sdr ? (settings?.sdr?.bands ?? []) : (settings?.ae?.gates ?? []);
  return (
    <li className="grid grid-cols-1 items-center gap-x-4 gap-y-1 py-3 text-sm sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1.3fr)_auto]">
      <Link to={`/plan/people/${card.person.id}`} className="truncate font-medium text-fg hover:underline">
        {card.person.name}
      </Link>
      <span className="text-fg-muted tabular-nums">
        {sdr ? `${formatNumber(sdr.points)} of ${formatNumber(sdr.quota)} pts` : ae ? `${money(ae.year_booked, "USD")} of ${money(ae.year_quota, "USD")}` : "–"}
        {sdr && sdr.pending_meetings ? ` (+${formatNumber(sdr.pending_meetings)} waiting)` : ""}
      </span>
      <div className="flex items-center gap-2">
        <Meter percent={percent} marks={marks} className="flex-1" />
        <span className="w-12 text-right text-fg-muted tabular-nums">{percentText(percent)}</span>
      </div>
      <div className="flex flex-wrap justify-end gap-1">
        {sdr && sdr.ramp ? <Tag color="blue">Ramp</Tag> : null}
        {ae && ae.ramp ? <Tag color="blue">Ramp</Tag> : null}
        {sdr && sdr.points < sdr.expected_by_now ? <Tag color="amber">Behind pace</Tag> : null}
        <Tag color={(sdr ?? ae)?.gate_met ? "green" : "gray"} dot>
          {(sdr ?? ae)?.gate_met ? "Gate met" : "Gate not met"}
        </Tag>
      </div>
    </li>
  );
}

/** Everyone the plan measures, SDRs then AEs, and every first meeting still waiting on an AE's call. */
export function TeamPlan({ settings }: { settings: PlanSettings | undefined }) {
  const team = useTeamPlan(undefined, { query: { refetchInterval: 5 * 60_000 } });
  if (team.isLoading) return <Skeleton className="h-72" />;
  if (team.error || !team.data) return <ErrorState title="Couldn't load the team plan" action={<Button onClick={() => void team.refetch()}>Try again</Button>} />;
  const { cards, waiting, month_label, quarter_label } = team.data;
  const sdrs = cards.filter((c) => c.plan_role === "sdr");
  const aes = cards.filter((c) => c.plan_role === "ae");
  if (!cards.length) {
    return (
      <EmptyState
        title="Nobody is on the plan yet"
        description="Choose who the plan measures as SDRs and AEs in Settings → Sales plan."
        action={
          <Button asChild>
            <Link to="/settings/plan">Open plan settings</Link>
          </Button>
        }
      />
    );
  }
  return (
    <div className="flex flex-col gap-4">
      {waiting.length ? (
        <Card>
          <CardHeader title="Waiting on an AE's call" actions={<Tag color="amber">{waiting.length}</Tag>} />
          <CardBody>
            <FirstMeetingRows meetings={waiting} who="ae" empty="" />
          </CardBody>
        </Card>
      ) : null}
      {sdrs.length ? (
        <Card>
          <CardHeader title={`SDRs · points in ${month_label}`} />
          <CardBody>
            <ul className="flex flex-col divide-y divide-line-subtle">
              {sdrs.map((card) => (
                <Row key={card.person.id} card={card} settings={settings} />
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
      {aes.length ? (
        <Card>
          <CardHeader title={`AEs · first-year ACV this year (${quarter_label} now)`} />
          <CardBody>
            <ul className="flex flex-col divide-y divide-line-subtle">
              {aes.map((card) => (
                <Row key={card.person.id} card={card} settings={settings} />
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
