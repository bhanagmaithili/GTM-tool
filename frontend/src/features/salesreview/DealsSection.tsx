import { Link } from "react-router-dom";

import type {
  LikelyDeal,
  RepPipeline,
  Speed,
} from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Card, CardBody, CardHeader, Tag } from "@/shared/ui";

const ago = (iso: string | null | undefined) => {
  if (!iso) return "never";
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  return days <= 0 ? "today" : `${days}d ago`;
};

/** The deals most likely to close, strongest first, each with the reasons that put it there. */
export function LikelyDeals({ deals }: { deals: LikelyDeal[] }) {
  return (
    <Card aria-label="Most likely to close" data-tour="review-likely">
      <CardHeader title="Most likely to close" />
      <CardBody className="flex flex-col gap-3">
        <p className="text-xs text-fg-muted">
          Ranked by how each deal is going: stage, engagement and its trend, the
          last touch on each side, momentum, the MEDDPICC forecast, risk flags
          and the last meeting. POC, commercial and workshop/MSA deals are
          always listed. Days are calendar days.
        </p>
        {deals.length ? (
          <ul className="divide-y divide-line text-sm">
            {deals.map((deal) => (
              <li
                key={deal.id}
                className="grid grid-cols-1 gap-x-4 gap-y-1 py-2 sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1.6fr)]"
              >
                <div className="min-w-0">
                  <Link
                    to={`/deals/${deal.id}`}
                    className="block truncate font-medium text-fg hover:underline"
                  >
                    {deal.name}
                  </Link>
                  <span className="text-xs text-fg-muted">
                    {deal.ae?.name ?? "No AE"} ·{" "}
                    {deal.value ? money(deal.value, deal.currency) : "no value"}
                    {deal.close_date ? ` · closes ${deal.close_date}` : ""}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
                  <Tag color="blue">{deal.stage_label}</Tag>
                  <span>
                    {deal.days_in_stage === null ||
                    deal.days_in_stage === undefined
                      ? ""
                      : `${deal.days_in_stage}d in stage`}
                  </span>
                  <span>
                    {deal.state_label}
                    {deal.trend ? ` · ${deal.trend}` : ""}
                  </span>
                  <span>
                    us {ago(deal.last_rep_at)} · them {ago(deal.last_client_at)}
                  </span>
                </div>
                <div className="text-xs text-fg-muted">
                  <span className="font-medium text-fg">{deal.score}</span>{" "}
                  {deal.reasons.slice(0, 4).join(" · ")}
                  {deal.flags.length ? (
                    <span className="text-tag-amber-fg">
                      {" "}
                      · {deal.flags.join(", ")}
                    </span>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-muted">No open deals to rank.</p>
        )}
      </CardBody>
    </Card>
  );
}

/** Every AE's open deals by stage against the stage limit, and what moved in the window. */
export function PipelinePerAe({ rows }: { rows: RepPipeline[] }) {
  return (
    <Card aria-label="The rest of the pipeline" data-tour="review-pipeline">
      <CardHeader title="The rest of the pipeline, per AE" />
      <CardBody className="flex flex-col gap-3 text-sm">
        {rows.map((row) => (
          <div key={row.ae?.id ?? "none"} className="flex flex-col gap-1">
            <p className="flex flex-wrap items-center justify-between gap-2 font-medium text-fg">
              <span>{row.ae?.name ?? "No AE"}</span>
              <span className="text-xs font-normal text-fg-muted">
                {formatNumber(row.deals)} open · {formatNumber(row.past_limit)}{" "}
                past the limit · {formatNumber(row.moved)} moved in the window
              </span>
            </p>
            <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted">
              {row.stages.map((cell) => (
                <li key={cell.stage}>
                  {cell.label}: {cell.deals}
                  {cell.avg_days !== null && cell.avg_days !== undefined
                    ? `, avg ${cell.avg_days}d`
                    : ""}
                  {cell.limit_days ? ` of ${cell.limit_days}d` : ""}
                  {cell.past_limit ? (
                    <span className="text-tag-amber-fg">{`, ${cell.past_limit} over`}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ))}
        {!rows.length ? <p className="text-fg-muted">No open deals.</p> : null}
        <p className="text-xs text-fg-muted">
          A stall limit is set in business days; it is shown here in calendar
          days (two more for every five).
        </p>
      </CardBody>
    </Card>
  );
}

const median = (days: number | null | undefined) =>
  days === null || days === undefined ? "–" : `${days}d`;

/** How fast deals move between the two stages John watches: how many moved in the window and the median days. */
export function SpeedSection({ speed }: { speed: Speed[] }) {
  return (
    <Card aria-label="Speed through the pipeline" data-tour="review-speed">
      <CardHeader title="Speed through the pipeline" />
      <CardBody className="flex flex-col gap-3 text-sm">
        {speed.map((step) => (
          <div key={step.label}>
            <p className="flex justify-between font-medium text-fg">
              <span>{step.label}</span>
              <span className="text-fg-muted">{`${step.team.moved} moved · median ${median(step.team.median_days)}`}</span>
            </p>
            <ul className="text-xs text-fg-muted">
              {step.reps.map((rep) => (
                <li
                  key={rep.who?.id ?? "none"}
                >{`${rep.who?.name ?? "No AE"}: ${rep.moved} moved, median ${median(rep.median_days)}`}</li>
              ))}
            </ul>
          </div>
        ))}
      </CardBody>
    </Card>
  );
}
