import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowRight, Layers, ShieldAlert, Target, Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetAnalyticsDeals, useGetAnalyticsMovement, useGetAnalyticsRisks } from "@/shared/api/generated/analytics/analytics";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import type { AeDeals, StageRow } from "@/shared/api/generated/model";
import { repPipelineDeals } from "@/shared/api/legacyDrilldowns";
import { dealHealth, pipelineBuckets, stageDeals } from "@/shared/api/legacyPerformance";
import { cn } from "@/shared/lib/cn";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { Button, Card, CardHeader, ErrorState, Skeleton, Tag, type TagColor } from "@/shared/ui";
import { compactMoney, SMALL_BASE } from "../charts/delta";
import { StatTile } from "../charts/StatTile";
import { fromBucketed, fromLine, fromOpenDeal, fromPerformance } from "../dealRows";
import { DrillSheet, type Drill } from "../DrillSheet";
import { stageLabel } from "../labels";
import { MovementStrip } from "../MovementStrip";
import { DealSizeCheck, RedAlerts } from "../PipelineChecks";
import { RiskList } from "../RiskList";
import { stageNames } from "../stagePhases";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CardTitle } from "./CardTitle";
import { MOMENTUM_LEGEND, MomentumBar } from "./MomentumBar";
import { NumberTable, type Column } from "./NumberTable";
import { many } from "./share";

const RISKS_SHOWN = 10;
const MOMENTUM: Record<string, { label: string; color: TagColor }> = { on_track: { label: "On track", color: "green" }, slowing: { label: "Slowing", color: "amber" }, stalled: { label: "Stalled", color: "red" } };
const BOARD_FILTER: Record<string, [string, string]> = { unanswered: ["engagement", "waiting_on_us"], stuck: ["stalled", "1"], quiet: ["attention", "1"] };

function boardLink(reason: string, reps: string[]): string {
  const params = new URLSearchParams({ mine: "0" });
  reps.forEach((id) => params.append("owner", id));
  if (BOARD_FILTER[reason]) params.set(...BOARD_FILTER[reason]);
  return `/deals?${params}`;
}

function StageTable({ stages, onStage }: { stages: StageRow[]; onStage: (row: StageRow) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line-subtle text-xs text-fg-muted">
            <th className="sticky left-0 bg-surface px-4 py-2 text-left font-medium">Stage</th>
            <th className="px-2 py-2 text-right font-medium">Deals</th>
            <th className="px-2 py-2 text-right font-medium">Amount</th>
            <th className="px-2 py-2 text-right font-medium whitespace-nowrap">No amount</th>
            <th className="px-2 py-2 text-right font-medium whitespace-nowrap">Median days here</th>
            <th className="px-4 py-2 text-left font-medium">
              <span className="inline-flex flex-wrap items-center gap-x-2">
                Momentum
                {MOMENTUM_LEGEND.map((item) => (
                  <span key={item.key} className="inline-flex items-center gap-1 font-normal">
                    <span aria-hidden className={cn("size-2 rounded-sm", item.fill)} /> {item.label}
                  </span>
                ))}
              </span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {stages.map((row) => (
            <tr key={row.id}>
              <th scope="row" className="sticky left-0 bg-surface px-4 py-1.5 text-left font-normal whitespace-nowrap text-fg">
                {stageLabel(row.label)}
              </th>
              <td className="px-2 py-1.5 text-right tabular-nums">
                <button type="button" onClick={() => onStage(row)} className="font-medium hover:underline">
                  {formatNumber(row.deals)}
                </button>
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums">{row.value ? compactMoney(row.value) : "—"}</td>
              <td className="px-2 py-1.5 text-right text-fg-muted tabular-nums">{row.no_value || ""}</td>
              <td className="px-2 py-1.5 text-right text-fg-muted tabular-nums">{row.med_days ?? ""}</td>
              <td className="px-4 py-1.5">{row.id === "closed_won" ? null : <MomentumBar row={row} />}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The open pipeline split into what's really pipeline, what's in demos and what's still early, then what's moving and what isn't. */
export function PipelineView({ scope }: { scope: AnalyticsScope }) {
  const params = v2Params(scope);
  const deals = useGetAnalyticsDeals(params, { query: { placeholderData: keepPreviousData } });
  const movement = useGetAnalyticsMovement(params, { query: { placeholderData: keepPreviousData } });
  const risks = useGetAnalyticsRisks(params, { query: { placeholderData: keepPreviousData } });
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const oneRep = scope.reps.length === 1 ? scope.reps[0] : undefined;
  const health = useQuery({ queryKey: ["analytics-deal-health", oneRep ?? "team"], queryFn: () => dealHealth(oneRep) });
  const buckets = useQuery({ queryKey: ["analytics-pipeline-buckets"], queryFn: pipelineBuckets });
  const [drill, setDrill] = useState<Drill | null>(null);
  const [reason, setReason] = useState("");
  const [everyRisk, setEveryRisk] = useState(false);
  if (deals.isLoading) return <Skeleton className="h-96" />;
  if (deals.error || !deals.data) return <ErrorState title="Couldn't load the deals" />;
  const d = deals.data;
  const names = stageNames(options);
  const label = (stage: string | null) => (stage ? (names[stage] ?? stageLabel(stage)) : "—");
  const flagged = (risks.data?.deals ?? []).filter((deal) => !reason || deal.reasons.some((r) => r.code === reason));
  const openStage = (row: StageRow) =>
    setDrill({
      key: ["stage", row.id, scope.reps, scope.geo],
      title: stageLabel(row.label),
      subtitle: row.id === "closed_won" ? "Won so far" : "Open now",
      columns: ["amount", "daysInStage"],
      load: async () => (await stageDeals(row.id, scope.reps, scope.geo)).map(fromPerformance(label)),
    });
  const aeColumns: Column<AeDeals>[] = [
    {
      key: "qualified",
      label: "Qualified pipeline",
      hint: "Open deals in Qualified or later: what the sales plan counts.",
      value: (r) => (r.qualified ? compactMoney(r.qualified_value) : "—"),
      sub: (r) => (r.qualified ? many(r.qualified, "deal") : ""),
      open: (r) =>
        r.id &&
        setDrill({
          key: ["rep-pipeline", r.id, scope.geo],
          title: "Open pipeline",
          subtitle: r.name,
          columns: ["amount", "stage"],
          load: async () => (await repPipelineDeals(r.id ?? "", scope.geo)).map(fromOpenDeal),
        }),
    },
    { key: "demo", label: "Demo stage", value: (r) => r.demo },
    { key: "early", label: "Early", hint: "Reprospect and Marketing lead: being worked, not pipeline yet.", value: (r) => r.early },
    { key: "stalled", label: "Stalled", hint: "The deal assistant's read on each open deal.", value: (r) => r.stalled },
    { key: "no_value", label: "No amount", value: (r) => r.no_value, alert: (r) => r.no_value > 10 },
  ];
  return (
    <div data-tour="analytics-pipeline" className={cn("flex flex-col gap-5 transition-opacity", deals.isPlaceholderData && "opacity-60")}>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatTile label="Qualified pipeline" value={compactMoney(d.qualified.value)} tone="good" hint="Open deals in Qualified or later." detail={`${many(d.qualified.deals, "deal")} · ${d.qualified.no_value} no amount`} />
        <StatTile label="In demo stage" value={compactMoney(d.demo.value)} hint="Demo scheduled and Demo done." detail={`${many(d.demo.deals, "deal")} · ${d.demo.no_value} no amount`} />
        <StatTile label="Early, not counted" value={compactMoney(d.early.value)} hint="Reprospect and Marketing lead. Being worked, not pipeline yet." detail={many(d.early.deals, "deal")} />
        <StatTile label="Won in the period" value={compactMoney(d.outcome.won_value)} hint="Deals won in the period, on their real close date when they have one. Test deals left out." detail={`${many(d.outcome.won, "deal")} · ${d.outcome.lost} lost`} />
        <StatTile
          label="Win rate"
          value={d.outcome.win_rate.pct === null || d.outcome.win_rate.pct === undefined ? "—" : `${Math.round(d.outcome.win_rate.pct)}%`}
          muted={d.outcome.win_rate.of < SMALL_BASE}
          hint="Won ÷ (won + lost) among deals that ended in the period. Greyed below ten."
          detail={`${d.outcome.win_rate.hits} of ${d.outcome.win_rate.of}`}
        />
      </div>
      <MovementStrip
        movement={movement.data}
        onOpen={(bucket) => setDrill({ key: ["movement", bucket.key, scope], title: bucket.label, subtitle: scopeLabel(scope), columns: ["amount", "stage", "note"], noteLabel: "What changed", rows: bucket.items.map(fromLine) })}
      />
      <Card className="min-w-0">
        <CardHeader
          title={
            <CardTitle icon={<Layers aria-hidden className="size-4 text-fg-muted" />} hint="Every open stage now, then wins so far. Momentum is the deal assistant's read of each open deal.">
              By stage · {d.on_track} on track, {d.slowing} slowing, {d.stalled} stalled
            </CardTitle>
          }
        />
        <StageTable stages={d.stages} onStage={openStage} />
      </Card>
      <div className="grid gap-5 xl:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Users aria-hidden className="size-4 text-fg-muted" />}>By AE</CardTitle>} />
          <NumberTable rows={d.by_ae} columns={aeColumns} rowKey={(r) => r.id ?? "none"} first={{ label: "AE on the deal", value: (r) => r.name }} />
        </Card>
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Target aria-hidden className="size-4 text-fg-muted" />}>Qualified deals</CardTitle>} />
          <ul className="divide-y divide-line-subtle">
            {d.top.map((deal) => (
              <li key={deal.id} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 px-4 py-2 text-sm">
                <Link to={`/deals/${deal.id}`} className="min-w-0 flex-1 basis-40 truncate font-medium text-fg hover:underline">
                  {deal.name}
                </Link>
                <span className="text-xs text-fg-muted">
                  {stageLabel(deal.stage)} · {deal.ae ?? "No AE"}
                </span>
                {deal.momentum && MOMENTUM[deal.momentum] ? <Tag color={MOMENTUM[deal.momentum].color}>{MOMENTUM[deal.momentum].label}</Tag> : null}
                <span className="w-14 text-right font-medium tabular-nums">{deal.value ? compactMoney(deal.value) : "—"}</span>
                <span className="w-20 text-right text-xs text-fg-muted">{deal.close_date ? formatDay(deal.close_date) : "No date"}</span>
              </li>
            ))}
            {!d.top.length ? <li className="px-4 py-6 text-center text-sm text-fg-muted">No qualified deals</li> : null}
          </ul>
        </Card>
      </div>
      <RiskList
        risks={risks.data}
        reason={reason}
        onReason={setReason}
        limit={everyRisk ? undefined : RISKS_SHOWN}
        footer={
          <div className="flex flex-wrap items-center justify-between gap-2">
            {flagged.length > RISKS_SHOWN ? (
              <Button size="sm" variant="ghost" onClick={() => setEveryRisk(!everyRisk)}>
                {everyRisk ? "Show the biggest only" : "Show every flagged deal"}
              </Button>
            ) : (
              <span />
            )}
            <Button asChild size="sm" variant="ghost">
              <Link to={boardLink(reason, scope.reps)}>
                Work them on the Deals board <ArrowRight />
              </Link>
            </Button>
          </div>
        }
      />
      <div className="grid gap-5 xl:grid-cols-2">
        <RedAlerts
          health={health.data}
          note={oneRep ? "This rep · geography doesn't apply" : "Whole team · geography doesn't apply"}
          onOpen={(key, title) => setDrill({ key: ["red-alert", key, oneRep], title, subtitle: "Open now", columns: ["amount", "daysInStage"], rows: (health.data?.red_alert_deals[key] ?? []).map(fromPerformance(label)) })}
        />
        <DealSizeCheck
          buckets={buckets.data}
          onOpen={(which, title) => setDrill({ key: ["size", which], title, subtitle: "Whole workspace", columns: ["amount", "stage"], rows: ((which === "late" ? buckets.data?.low_value_late_stage_deals : buckets.data?.small_avg_deals) ?? []).map(fromBucketed) })}
        />
      </div>
      <Card className="min-w-0">
        <CardHeader title={<CardTitle icon={<ShieldAlert aria-hidden className="size-4 text-fg-muted" />}>Before you lean on these</CardTitle>} />
        <ul className="flex flex-col gap-1.5 px-4 py-3 text-sm text-fg-muted">
          <li>{formatNumber(d.import_day)} of {formatNumber(d.deals_total)} deals carry the import date, 20 Feb, as their created date, so they're left out of cycle and conversion.</li>
          <li>First-year ACV is set on {formatNumber(d.with_acv)} deals, so attainment mostly uses the deal's amount.</li>
          <li>{formatNumber(d.meetings_unmarked)} past calendar meetings were never marked held, so held is read from tl;dv and stage moves.</li>
          <li>{formatNumber(d.first_meetings_marked)} first meetings have been marked qualified. SDR points on the Sales plan count only those.</li>
        </ul>
      </Card>
      {drill ? <DrillSheet drill={drill} onClose={() => setDrill(null)} /> : null}
    </div>
  );
}
