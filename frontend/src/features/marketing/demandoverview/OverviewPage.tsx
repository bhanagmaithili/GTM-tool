import { ArrowLeft, LayoutDashboard } from "lucide-react";
import { useState } from "react";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { Link } from "react-router-dom";

import { formatDate } from "@/shared/lib/format";
import { Button, Card, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag, Toolbar } from "@/shared/ui";
import { type Days, type Metric, type Slice, useOverview } from "./overviewApi";

const usd = (v: string | number | null, digits = 0) => (v === null ? "" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: digits }));
const num = (n: number) => n.toLocaleString("en-US");
const SERIES = ["var(--color-series-1)", "var(--color-series-2)", "var(--color-series-3)", "var(--color-series-4)", "var(--color-series-5)", "var(--color-series-6)"];
const METRICS: [Metric, string][] = [["mqls", "MQLs"], ["sqls", "SQLs"], ["leads", "Leads"]];
const BAND_LABEL = { hot: "Hot MQL", ready_for_sdr: "MQL" } as const;

function Tile({ label, value, plan, note }: { label: string; value: string; plan?: string; note?: string }) {
  return (
    <Card className="flex flex-col gap-0.5 p-4">
      <span className="text-xs text-fg-muted">{label}</span>
      <span className="text-2xl font-semibold tabular-nums">{value}</span>
      {plan ? <span className="text-xs text-fg-muted">{plan}</span> : null}
      {note ? <span className="text-xs text-fg-muted">{note}</span> : null}
    </Card>
  );
}

function Split({ slices, metric }: { slices: Slice[]; metric: Metric }) {
  if (!slices.length) return <EmptyState title="Nothing in this period" description="No people entered this stage in the period." />;
  const total = slices.reduce((n, s) => n + s.count, 0);
  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="size-48" role="img" aria-label={`${metric} by channel, ${num(total)} in all`}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={slices} dataKey="count" nameKey="channel" innerRadius={48} outerRadius={88} stroke="var(--color-surface)" strokeWidth={2} isAnimationActive={false}>
              {slices.map((s, i) => <Cell key={s.channel} fill={SERIES[i % SERIES.length]} />)}
            </Pie>
            <Tooltip formatter={(value: number, name: string) => [`${num(value)} (${((100 * value) / total).toFixed(1)}%)`, name]} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="flex min-w-60 flex-col gap-1.5 text-sm" aria-label="Channels">
        {slices.map((s, i) => (
          <li key={s.channel} className="flex flex-col">
            <span className="flex items-center gap-2"><svg aria-hidden viewBox="0 0 10 10" className="size-2.5"><rect width="10" height="10" rx="2" fill={SERIES[i % SERIES.length]} /></svg><span className="font-medium">{s.channel}</span><span className="ml-auto tabular-nums">{num(s.count)} · {s.pct}%</span></span>
            {s.members.length ? <span className="ml-4.5 text-xs text-fg-muted">{s.members.map((m) => `${m.channel} ${m.count}`).join(", ")}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Marketing > Workflows > Overview: the funnel for the last 7, 30 or 90 days (India time), each stage counting the people who entered it, the MQL split by channel, the score bands, spend against budget, and cost per MQL next to the year's plan. Read only. */
export default function OverviewPage() {
  const [days, setDays] = useState<Days>(30);
  const [metric, setMetric] = useState<Metric>("mqls");
  const [band, setBand] = useState<"hot" | "ready_for_sdr" | null>(null);
  const q = useOverview(days, band);
  const o = q.data;
  return (
    <Page>
      <PageHeader
        icon={<IconMark><LayoutDashboard /></IconMark>}
        eyebrow={<Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"><ArrowLeft className="size-3.5" /> Back</Link>}
        title="Overview"
        description="Which channels bring leads that become pipeline, and what they cost. Each stage counts the people who entered it in the period."
      />
      <Toolbar>
        {([7, 30, 90] as Days[]).map((d) => <Button key={d} size="sm" variant={days === d ? "primary" : "secondary"} onClick={() => setDays(d)}>Last {d} days</Button>)}
        {o ? <span className="ml-2 text-xs text-fg-muted">{formatDate(o.period.start)} to {formatDate(o.period.end)} (India time)</span> : null}
      </Toolbar>
      <div className="flex flex-col gap-4 p-4 md:p-6">
        {q.error ? <ErrorState title="The overview could not be loaded" /> : !o ? <Skeleton className="h-64" /> : (
          <>
            {o.alerts.length ? (
              <div className="flex flex-wrap gap-2" aria-label="To do">
                {o.alerts.map((a) => <Link key={a.key} to={a.to} className="rounded-full border border-line px-3 py-1 text-sm hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"><strong>{a.count}</strong> {a.title}</Link>)}
              </div>
            ) : null}
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Tile label="MQLs" value={num(o.funnel.mqls)} note={`${num(o.funnel.mql_accounts)} accounts`} plan={`${num(o.fiscal_year.mqls)} of ${num(o.targets.mqls)} this year (${o.targets.fiscal_year})`} />
              <Tile label="Cost per MQL" value={o.spend.cost_per_mql ? usd(o.spend.cost_per_mql, 2) : "No spend yet"} note={o.spend.total ? `${usd(o.spend.total)} spent on channels with spend` : undefined} />
              <Tile label="Pipeline created" value={usd(o.funnel.pipeline_usd)} plan={`${usd(o.fiscal_year.pipeline_usd)} of ${usd(o.targets.pipeline_usd)} this year`} />
              <Tile label="Closed won" value={num(o.funnel.closed_won)} plan={`${num(o.fiscal_year.closed_won)} of ${num(o.targets.closed_won)} this year`} />
            </div>
            <Card className="flex flex-wrap items-center gap-x-6 gap-y-2 p-4 text-sm" aria-label="Funnel">
              {[["Leads", o.funnel.leads], ["MQLs", o.funnel.mqls], ["SQLs", o.funnel.sqls], ["Opportunities", o.funnel.opportunities], ["Closed won", o.funnel.closed_won]].map(([label, n], i) => (
                <span key={label as string} className="flex items-baseline gap-1.5">{i ? <span aria-hidden className="text-fg-muted">→</span> : null}<span className="text-fg-muted">{label}</span><strong className="tabular-nums">{num(n as number)}</strong></span>
              ))}
            </Card>
            <Card className="flex flex-col gap-3 p-4">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold">Channel split</h2>
                <div className="ml-auto flex gap-1" role="group" aria-label="Count">{METRICS.map(([key, label]) => <Button key={key} size="sm" variant={metric === key ? "primary" : "secondary"} onClick={() => setMetric(key)}>{label}</Button>)}</div>
              </div>
              <Split slices={o.split[metric]} metric={metric} />
            </Card>
            <Card className="flex flex-col gap-2 p-4" aria-label="Bands">
              <h2 className="text-base font-semibold">Bands</h2>
              <p className="text-xs text-fg-muted">People who arrived in the period, by score band. Pushed by marketing counts the pushes made in the period.</p>
              <div className="flex flex-wrap gap-2">{o.bands.map((b) => <span key={b.key} className="rounded-md border border-line px-3 py-1.5 text-sm">{b.label} <strong className="tabular-nums">{num(b.count)}</strong></span>)}</div>
            </Card>
            <Card className="overflow-x-auto" aria-label="By channel">
              <h2 className="p-4 pb-2 text-base font-semibold">By channel</h2>
              {!o.groups.length ? <EmptyState title="No channels yet" description="Leads appear here once they arrive in the period." /> : (
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs text-fg-muted"><th className="px-4 py-2">Channel</th><th className="text-right">Leads</th><th className="text-right">MQLs</th><th className="text-right">SQLs</th><th className="text-right">Pipeline</th><th className="text-right">Won</th><th className="text-right">Spend</th><th className="text-right">Budget</th><th className="pr-4 text-right">Cost per MQL</th></tr></thead>
                  <tbody>
                    {o.groups.map((g) => (
                      <GroupRows key={g.group} g={g} />
                    ))}
                  </tbody>
                </table>
              )}
              <p className="px-4 py-2 text-xs text-fg-muted">Spend is US dollars from the uploaded ad exports ({o.spend.source}){o.spend.as_of ? `, last upload ${formatDate(o.spend.as_of)}` : ""}. {o.spend.left_out_currencies.length ? `Left out, not in US dollars: ${o.spend.left_out_currencies.join(", ")}. ` : ""}Cost per MQL divides spend by the MQLs of channels that have spend. Spend and cost are blank where a channel has none.</p>
            </Card>
            <Card className="flex flex-col gap-3 p-4" aria-label="Hand-off">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold">Hand-off</h2>
                <div className="ml-auto flex gap-1" role="group" aria-label="Band">
                  <Button size="sm" variant={band === null ? "primary" : "secondary"} onClick={() => setBand(null)}>All</Button>
                  <Button size="sm" variant={band === "hot" ? "primary" : "secondary"} onClick={() => setBand("hot")}>Hot MQL</Button>
                  <Button size="sm" variant={band === "ready_for_sdr" ? "primary" : "secondary"} onClick={() => setBand("ready_for_sdr")}>MQL</Button>
                </div>
              </div>
              {!o.handoff.length ? <p className="text-sm text-fg-muted">Nobody is waiting to be handed to Sales.</p> : (
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs text-fg-muted"><th className="py-1">Person</th><th>Channel</th><th>Band</th><th className="text-right">Score</th><th>Owner</th></tr></thead>
                  <tbody>
                    {o.handoff.map((h) => (
                      <tr key={h.lead_id} className="border-t border-line-subtle">
                        <td className="py-1.5"><div className="font-medium">{h.name}</div><div className="text-xs text-fg-muted">{h.company ?? ""}</div></td>
                        <td className="text-xs text-fg-muted">{h.channel ?? "Not placed"}</td>
                        <td><Tag color={h.band === "hot" ? "red" : "green"}>{BAND_LABEL[h.band]}</Tag>{h.pushed ? <span className="ml-1 text-xs text-fg-muted">Pushed by marketing</span> : null}</td>
                        <td className="text-right tabular-nums">{h.combined ?? ""}</td>
                        <td className="text-xs text-fg-muted">{h.assigned ? "Assigned" : "Waiting"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </>
        )}
      </div>
    </Page>
  );
}

function GroupRows({ g }: { g: NonNullable<ReturnType<typeof useOverview>["data"]>["groups"][number] }) {
  return (
    <>
      <tr className="border-t border-line bg-surface-muted/40 font-semibold">
        <td className="px-4 py-1.5">{g.group}</td><td className="text-right tabular-nums">{num(g.subtotal.leads)}</td><td className="text-right tabular-nums">{num(g.subtotal.mqls)}</td><td className="text-right tabular-nums">{num(g.subtotal.sqls)}</td>
        <td className="text-right tabular-nums">{usd(g.subtotal.pipeline_usd)}</td><td className="text-right tabular-nums">{num(g.subtotal.closed_won)}</td><td className="text-right tabular-nums">{usd(g.subtotal.spend)}</td><td />
        <td className="pr-4 text-right tabular-nums">{usd(g.subtotal.cost_per_mql, 2)}</td>
      </tr>
      {g.rows.map((r) => (
        <tr key={r.channel} className="border-t border-line-subtle">
          <td className="py-1.5 pl-8">{r.channel}</td><td className="text-right tabular-nums">{num(r.leads)}</td><td className="text-right tabular-nums">{num(r.mqls)}</td><td className="text-right tabular-nums">{num(r.sqls)}</td>
          <td className="text-right tabular-nums">{usd(r.pipeline_usd)}</td><td className="text-right tabular-nums">{num(r.closed_won)}</td><td className="text-right tabular-nums">{usd(r.spend)}</td><td className="text-right tabular-nums">{usd(r.budget)}</td>
          <td className="pr-4 text-right tabular-nums">{usd(r.cost_per_mql, 2)}</td>
        </tr>
      ))}
    </>
  );
}
