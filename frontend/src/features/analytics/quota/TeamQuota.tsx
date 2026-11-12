import { Link } from "react-router-dom";

import type { PlanSettings, Scorecard, TeamPlan } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { FigureLink } from "@/features/plan/FigureLink";
import { FirstMeetingRows } from "@/features/plan/FirstMeetingRows";
import { Meter } from "@/features/plan/Meter";
import { dealsLink, meetingsLink, type PlanPeriod } from "@/features/plan/planFilter";
import { percentText } from "@/features/plan/planFormat";
import { Button, Card, CardBody, CardHeader, EmptyState, Tag } from "@/shared/ui";

function Row({ card, settings, search, period }: { card: Scorecard; settings: PlanSettings | undefined; search: string; period: PlanPeriod }) {
  const sdr = card.sdr;
  const ae = card.ae;
  const quarter = sdr?.period === "quarter";
  const percent = sdr ? (quarter ? sdr.quarter_attainment : sdr.attainment) : (ae?.quarter_attainment ?? null);
  const marks = sdr && !quarter ? (settings?.sdr?.bands ?? []) : [];
  const pending = sdr ? (quarter ? sdr.quarter_pending_meetings : sdr.pending_meetings) : 0;
  const pipeline = ae?.pipeline_needed ? Math.round((100 * ae.open_pipeline) / ae.pipeline_needed) : null;
  return (
    <li className="grid grid-cols-1 items-center gap-x-4 gap-y-1 py-3 text-sm sm:grid-cols-[minmax(0,1.1fr)_minmax(0,1.1fr)_minmax(0,1.3fr)_minmax(0,1fr)_auto]">
      <Link to={`/sales-analytics/quota?${search}${search ? "&" : ""}person=${card.person.id}`} className="truncate font-medium text-fg hover:underline">
        {card.person.name}
      </Link>
      <span className="text-fg-muted tabular-nums">
        {sdr ? (
          <>
            <FigureLink to={meetingsLink("counted", card.person.id, period)} count={quarter ? sdr.quarter_points : sdr.points}>
              {formatNumber(quarter ? sdr.quarter_points : sdr.points)} of {formatNumber(quarter ? sdr.quarter_quota : sdr.quota)} pts
            </FigureLink>
            {pending ? (
              <>
                {" "}
                (+
                <FigureLink to={meetingsLink("pending", card.person.id, period)} count={pending}>
                  {formatNumber(pending)} waiting
                </FigureLink>
                )
              </>
            ) : null}
          </>
        ) : ae ? (
          <FigureLink to={dealsLink("won", card.person.id, "quarter")} count={ae.quarter_booked}>
            {money(ae.quarter_booked, "USD")} of {money(ae.quarter_quota, "USD")}
          </FigureLink>
        ) : (
          "–"
        )}
      </span>
      <div className="flex items-center gap-2">
        <Meter percent={percent} marks={marks} className="flex-1" />
        <span className="w-12 text-right text-fg-muted tabular-nums">{percentText(percent)}</span>
      </div>
      <span className="text-fg-muted tabular-nums">
        {ae ? (
          <FigureLink to={dealsLink("open_qualified", card.person.id, "quarter")} count={ae.open_pipeline}>
            Next quarter cover {percentText(pipeline)}
          </FigureLink>
        ) : null}
      </span>
      <div className="flex flex-wrap justify-end gap-1">
        {card.start_date_needed ? <Tag color="amber">Start date needed</Tag> : null}
        {(sdr ?? ae)?.ramp ? <Tag color="blue">Ramp</Tag> : null}
        <Tag color={(sdr ?? ae)?.gate_met ? "green" : "gray"} dot>
          {(sdr ?? ae)?.gate_met ? "Gate met" : "Gate not met"}
        </Tag>
      </div>
    </li>
  );
}

/** Everyone the plan measures for the month or quarter: closures, pipeline cover, activity gate, and what needs attention. */
export function TeamQuota({ team, settings, search, canEdit }: { team: TeamPlan; settings: PlanSettings | undefined; search: string; canEdit: boolean }) {
  const { cards, waiting } = team;
  const sdrs = cards.filter((c) => c.plan_role === "sdr");
  const aes = cards.filter((c) => c.plan_role === "ae");
  const noStart = cards.filter((c) => c.start_date_needed);
  const noSdr = waiting.filter((m) => !m.sdr && !m.inbound);
  const oldest = waiting[0];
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
    <div className="flex flex-col gap-4" data-tour="quota-team">
      {waiting.length || noStart.length ? (
        <Card>
          <CardHeader title="Needs attention" />
          <CardBody className="flex flex-col gap-1 text-sm text-fg">
            {waiting.length ? (
              <p>
                <FigureLink to={meetingsLink("waiting_all", "", team.showing === "quarter" ? "quarter" : "month")} count={waiting.length}>
                  {waiting.length} first meeting{waiting.length === 1 ? "" : "s"}
                </FigureLink>{" "}
                waiting on an AE&apos;s call{oldest ? `, the oldest from ${new Date(oldest.at).toLocaleDateString()}` : ""}.
                {noSdr.length ? (
                  <>
                    {" "}
                    <FigureLink to={meetingsLink("waiting_no_sdr", "", team.showing === "quarter" ? "quarter" : "month")} count={noSdr.length}>
                      {noSdr.length} of them
                    </FigureLink>{" "}
                    have no SDR, so they earn nobody points.
                  </>
                ) : null}
              </p>
            ) : null}
            {noStart.length ? <p>
                Start date needed for{" "}
                <Link to="/settings/plan" className="underline decoration-line underline-offset-2 hover:decoration-fg">
                  {noStart.map((c) => c.person.name).join(", ")}
                </Link>
                : ramp can&apos;t be told without it.
              </p> : null}
            {canEdit ? (
              <Link to="/settings/plan" className="text-accent hover:underline">
                Edit quotas and start dates
              </Link>
            ) : null}
          </CardBody>
        </Card>
      ) : null}
      {sdrs.length ? (
        <Card>
          <CardHeader title={`SDRs · points in ${team.showing === "quarter" ? team.quarter_label : team.month_label}`} />
          <CardBody>
            <ul className="flex flex-col divide-y divide-line-subtle">
              {sdrs.map((card) => (
                <Row key={card.person.id} card={card} settings={settings} search={search} period={team.showing === "quarter" ? "quarter" : "month"} />
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
      {aes.length ? (
        <Card>
          <CardHeader title={`AEs · first-year ACV in ${team.quarter_label}`} />
          <CardBody>
            <ul className="flex flex-col divide-y divide-line-subtle">
              {aes.map((card) => (
                <Row key={card.person.id} card={card} settings={settings} search={search} period={team.showing === "quarter" ? "quarter" : "month"} />
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
      {waiting.length ? (
        <Card>
          <CardHeader title="Waiting on an AE's call" actions={<Tag color="amber">{waiting.length}</Tag>} />
          <CardBody>
            <FirstMeetingRows meetings={waiting} who="ae" empty="" />
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
