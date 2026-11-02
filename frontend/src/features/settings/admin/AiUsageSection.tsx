import { BarChart3, BrainCircuit, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { useState } from "react";

import { ColumnChart } from "@/features/analytics/charts/ColumnChart";
import { useGetAiUsage } from "@/shared/api/generated/assistant/assistant";
import { formatDateTime, formatNumber, formatRelative } from "@/shared/lib/format";
import { EmptyState, ErrorState, Segmented, Skeleton, Tag } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { AiSettingsCard } from "./AiSettingsCard";

// A Zippy answer costs a fraction of a cent, so small amounts keep enough digits to tell apart.
const usd = (value: number) => (value === 0 ? "$0" : value < 0.01 ? `$${value.toFixed(4)}` : value < 1 ? `$${value.toFixed(3)}` : `$${value.toFixed(2)}`);
// Research and prep count toward the Zippy allowance but aren't Zippy conversations.
const NAMED: Record<string, string> = { "zippy.research.account": "Account research", "zippy.prep.call": "Call prep", "zippy.prep.meeting": "Meeting prep", "meetings.attendance": "Who joined a meeting", "outreach.tone_read": "Tone read", feedback_read: "Reading feedback" };
const feature = (key: string) => NAMED[key] ?? (key === "zippy" ? "Zippy · questions" : key.replace(/^zippy\./, "Zippy · ").replace(/_/g, " "));
const SUBJECT_PATH = { account: "/accounts/", prospect: "/prospects/", meeting: "/meetings/" } as const;
// The chart counts cents so its axis ticks land on round amounts.
const cents = (value: number) => usd(value / 100);
const tokens = (n: number) => (n >= 10_000 ? `${Math.round(n / 1000)}k` : formatNumber(n));

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2.5">
      <p className="text-xs text-fg-muted">{label}</p>
      <p className="mt-0.5 text-lg font-semibold text-fg tabular-nums">{value}</p>
      {hint ? <p className="text-[11px] text-fg-subtle">{hint}</p> : null}
    </div>
  );
}

/** Who uses AI and what it costs: an audit of amounts, never of what people asked. */
export function AiUsageSection(_props: SectionProps) {
  const [days, setDays] = useState<"7" | "30" | "90">("30");
  const usage = useGetAiUsage({ days: Number(days) });
  const u = usage.data;
  return (
    <div className="flex flex-col gap-4">
      <AiSettingsCard />
      <SettingsCard
        title="Spend"
        icon={<BarChart3 aria-hidden className="size-4 text-fg-muted" />}
        description="Every request to a model, priced at the model's rates. Amounts only: what people asked stays in their own conversations."
        actions={
          <Segmented
            label="Period"
            value={days}
            onChange={setDays}
            options={[
              { value: "7", label: "7 days" },
              { value: "30", label: "30 days" },
              { value: "90", label: "90 days" },
            ]}
          />
        }
      >
        {usage.isLoading ? (
          <Skeleton className="m-4 h-48" />
        ) : usage.error || !u ? (
          <ErrorState title="Couldn't load AI usage" />
        ) : !u.calls ? (
          <EmptyState title="No AI use yet in this period" description="Answers show up here as soon as people ask Zippy." />
        ) : (
          <div className="flex flex-col gap-4 px-4 py-3">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Tile label="This month" value={usd(u.month_usd)} />
              <Tile label={`Last ${u.days} days`} value={usd(u.total_usd)} />
              <Tile label="Requests" value={formatNumber(u.calls)} hint="An answer can take a few" />
              <Tile label="People" value={formatNumber(u.people)} />
            </div>
            <ColumnChart
              data={u.by_day.map((d) => ({ day: d.day.slice(5), cost: Math.round(d.cost_usd * 100) }))}
              xKey="day"
              series={[{ key: "cost", label: "Spend", color: "var(--color-series-1)" }]}
              height={160}
              format={cents}
            />
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                { title: "By feature", rows: u.by_feature },
                { title: "By model", rows: u.by_model },
              ].map((group) => (
                <div key={group.title}>
                  <p className="mb-1 text-xs font-medium text-fg-muted">{group.title}</p>
                  <ul className="divide-y divide-line-subtle rounded-md border border-line text-sm">
                    {group.rows.map((row) => (
                      <li key={row.key} className="flex items-center justify-between gap-3 px-3 py-1.5">
                        <span className="min-w-0 truncate text-fg">{row.label}</span>
                        <span className="shrink-0 text-xs text-fg-muted tabular-nums">{`${formatNumber(row.calls)} · ${usd(row.cost_usd)}`}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>
        )}
      </SettingsCard>
      {u && u.calls ? (
        <SettingsCard title="By person" icon={<Users aria-hidden className="size-4 text-fg-muted" />} description={`The last ${u.days} days, most spend first.`}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[36rem] text-sm">
              <thead>
                <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
                  <th className="px-4 py-2 font-medium">Person</th>
                  <th className="px-2 py-2 text-right font-medium">Answers</th>
                  <th className="px-2 py-2 text-right font-medium">Tokens in / out</th>
                  <th className="px-2 py-2 text-right font-medium">Spend</th>
                  <th className="px-4 py-2 text-right font-medium">Last used</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {u.by_person.map((p) => (
                  <tr key={p.user.id}>
                    <td className="px-4 py-2">
                      <span className="text-fg">{p.user.name}</span> {p.role ? <Tag className="ml-1 uppercase">{p.role}</Tag> : null}
                    </td>
                    <td className="px-2 py-2 text-right tabular-nums">{formatNumber(p.answers)}</td>
                    <td className="px-2 py-2 text-right text-fg-muted tabular-nums">{`${tokens(p.input_tokens)} / ${tokens(p.output_tokens)}`}</td>
                    <td className="px-2 py-2 text-right font-medium tabular-nums">{usd(p.cost_usd)}</td>
                    <td className="px-4 py-2 text-right text-xs text-fg-muted">{p.last_used ? formatRelative(p.last_used) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <details className="border-t border-line-subtle px-4 py-2.5">
            <summary className="cursor-pointer text-xs text-fg-muted hover:text-fg">{`Latest ${u.recent.length} requests`}</summary>
            <ul className="mt-2 flex flex-col divide-y divide-line-subtle text-xs">
              {u.recent.map((call, index) => (
                <li key={index} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-1.5">
                  <span className="w-36 shrink-0 text-fg-muted">{formatDateTime(call.at)}</span>
                  <span className="min-w-0 flex-1 truncate text-fg">{`${call.user?.name ?? "System"} · ${feature(call.feature)}`}</span>
                  <span className="text-fg-muted tabular-nums">{`${tokens(call.input_tokens)} in${call.cache_read_tokens ? ` (+${tokens(call.cache_read_tokens)} cached)` : ""} · ${tokens(call.output_tokens)} out`}</span>
                  <span className="w-16 text-right font-medium tabular-nums">{usd(call.cost_usd)}</span>
                  {call.outcome === "error" ? <Tag color="red">Failed</Tag> : null}
                </li>
              ))}
            </ul>
          </details>
        </SettingsCard>
      ) : null}
      {u && u.runs.length ? (
        <SettingsCard
          title="Research and prep"
          icon={<BrainCircuit aria-hidden className="size-4 text-fg-muted" />}
          description={`Every account research, call prep and meeting prep in the last ${u.days} days: who asked, for what, and what it cost (searches included). Nothing runs unless someone asks.`}
          status={<Tag>{`${formatNumber(u.runs.length)} runs · ${usd(u.runs.reduce((sum, run) => sum + run.cost_usd, 0))}`}</Tag>}
        >
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <thead>
                <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
                  <th className="px-4 py-2 font-medium">When</th>
                  <th className="px-2 py-2 font-medium">What</th>
                  <th className="px-2 py-2 font-medium">For</th>
                  <th className="px-2 py-2 font-medium">Asked by</th>
                  <th className="px-2 py-2 text-right font-medium">Searches</th>
                  <th className="px-4 py-2 text-right font-medium">Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {u.runs.map((run, index) => (
                  <tr key={index}>
                    <td className="px-4 py-2 text-xs whitespace-nowrap text-fg-muted">{formatDateTime(run.at)}</td>
                    <td className="px-2 py-2 whitespace-nowrap">
                      {run.label} {run.status === "failed" ? <Tag color="red">Failed</Tag> : run.status === "running" ? <Tag color="blue">Running</Tag> : null}
                    </td>
                    <td className="max-w-56 truncate px-2 py-2">
                      {run.subject_id ? (
                        <Link to={`${SUBJECT_PATH[run.subject_type]}${run.subject_id}`} className="text-fg hover:underline">
                          {run.subject}
                        </Link>
                      ) : (
                        run.subject
                      )}
                    </td>
                    <td className="px-2 py-2 whitespace-nowrap text-fg">{run.user?.name ?? "System"}</td>
                    <td className="px-2 py-2 text-right text-fg-muted tabular-nums">{formatNumber(run.searches)}</td>
                    <td className="px-4 py-2 text-right font-medium tabular-nums">{usd(run.cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SettingsCard>
      ) : null}
    </div>
  );
}
