import { Fragment, useState } from "react";
import { Link } from "react-router-dom";

import type { RepPipeline } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Card, CardBody, CardHeader, Tag } from "@/shared/ui";

type Pick = { ae: string; stage: string | null } | null;

/** Every AE's open deals as a table: one row per AE, a column per stage, a totals row. A number opens the deals behind it. */
export function PipelinePerAe({ rows }: { rows: RepPipeline[] }) {
  const [pick, setPick] = useState<Pick>(null);
  const stages: { stage: string; label: string }[] = [];
  for (const row of rows)
    for (const cell of row.stages)
      if (!stages.some((s) => s.stage === cell.stage))
        stages.push({ stage: cell.stage, label: cell.label });
  const key = (row: RepPipeline) => row.ae?.id ?? "none";
  const cellOf = (row: RepPipeline, stage: string) =>
    row.stages.find((c) => c.stage === stage);
  const open = (ae: string, stage: string | null) =>
    setPick(pick?.ae === ae && pick.stage === stage ? null : { ae, stage });
  const total = (stage: string) =>
    rows.reduce((n, row) => n + (cellOf(row, stage)?.deals ?? 0), 0);
  const num = "px-2 py-1.5 text-right tabular-nums";
  const button = (
    ae: string,
    stage: string | null,
    text: string,
    over = false,
  ) => (
    <button
      type="button"
      className={`hover:underline ${over ? "text-tag-amber-fg" : "text-fg"}`}
      aria-label={`Show deals: ${text}`}
      onClick={() => open(ae, stage)}
    >
      {text}
    </button>
  );
  return (
    <Card aria-label="The rest of the pipeline" data-tour="review-pipeline">
      <CardHeader title="The rest of the pipeline, per AE" />
      <CardBody className="flex flex-col gap-3 text-sm">
        {rows.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-line text-xs text-fg-muted">
                  <th className="px-2 py-1.5 text-left font-medium">AE</th>
                  <th className={`${num} font-medium`}>Open deals</th>
                  <th className={`${num} font-medium`}>Pipeline value</th>
                  {stages.map((s) => (
                    <th key={s.stage} className={`${num} font-medium`}>
                      {s.label}
                    </th>
                  ))}
                  <th
                    className={`${num} font-medium`}
                    title="Open deals past their stage limit"
                  >
                    Past limit
                  </th>
                  <th
                    className={`${num} font-medium`}
                    title="Stage moves into a stage in the window"
                  >
                    Moved
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const id = key(row);
                  const shown =
                    pick?.ae === id
                      ? (row.items ?? []).filter(
                          (d) => !pick.stage || d.stage === pick.stage,
                        )
                      : [];
                  return (
                    <Fragment key={id}>
                      <tr className="border-b border-line-subtle">
                        <td className="px-2 py-1.5 font-medium text-fg">
                          <button
                            type="button"
                            className="mr-1 text-fg-muted"
                            aria-label={`${pick?.ae === id ? "Hide" : "Show"} deals of ${row.ae?.name ?? "No AE"}`}
                            onClick={() => open(id, null)}
                          >
                            {pick?.ae === id ? "−" : "+"}
                          </button>
                          {row.ae?.name ?? "No AE"}
                        </td>
                        <td className={num}>
                          {button(id, null, formatNumber(row.deals))}
                        </td>
                        <td className={num}>{money(row.value ?? 0, "USD")}</td>
                        {stages.map((s) => {
                          const cell = cellOf(row, s.stage);
                          return (
                            <td
                              key={s.stage}
                              className={num}
                              title={
                                cell?.limit_days
                                  ? `Limit ${cell.limit_days}d${cell.avg_days != null ? `, average ${cell.avg_days}d` : ""}`
                                  : undefined
                              }
                            >
                              {cell
                                ? button(id, s.stage, formatNumber(cell.deals))
                                : "–"}
                              {cell?.past_limit ? (
                                <span className="text-tag-amber-fg">{` (${cell.past_limit} over)`}</span>
                              ) : null}
                            </td>
                          );
                        })}
                        <td className={num}>
                          {row.past_limit
                            ? button(
                                id,
                                null,
                                formatNumber(row.past_limit),
                                true,
                              )
                            : "0"}
                        </td>
                        <td className={num}>{formatNumber(row.moved)}</td>
                      </tr>
                      {pick?.ae === id ? (
                        <tr className="border-b border-line-subtle bg-surface-raised">
                          <td colSpan={stages.length + 5} className="px-2 py-2">
                            <table className="w-full text-xs">
                              <thead>
                                <tr className="text-fg-muted">
                                  <th className="py-1 text-left font-medium">
                                    Deal
                                  </th>
                                  <th className="py-1 text-left font-medium">
                                    Account
                                  </th>
                                  <th className="py-1 text-left font-medium">
                                    Stage
                                  </th>
                                  <th className="py-1 text-right font-medium">
                                    Value
                                  </th>
                                  <th className="py-1 text-right font-medium">
                                    Days in stage
                                  </th>
                                  <th className="py-1 pl-3 text-left font-medium">
                                    Next step
                                  </th>
                                </tr>
                              </thead>
                              <tbody>
                                {shown.map((d) => (
                                  <tr key={d.id}>
                                    <td className="py-1">
                                      <Link
                                        to={`/deals/${d.id}`}
                                        className="font-medium text-fg hover:underline"
                                      >
                                        {d.name}
                                      </Link>
                                    </td>
                                    <td className="py-1 text-fg-muted">
                                      {d.account ?? ""}
                                    </td>
                                    <td className="py-1">
                                      <Tag color="blue">{d.stage_label}</Tag>
                                    </td>
                                    <td className="py-1 text-right tabular-nums">
                                      {d.value
                                        ? money(d.value, d.currency)
                                        : "–"}
                                    </td>
                                    <td
                                      className={`py-1 text-right tabular-nums ${d.past_limit ? "text-tag-amber-fg" : ""}`}
                                    >
                                      {d.days_in_stage ?? "–"}
                                    </td>
                                    <td className="py-1 pl-3 text-fg-muted">
                                      {d.next_step ?? "None set"}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
              <tfoot>
                <tr className="font-medium text-fg">
                  <td className="px-2 py-1.5">Total</td>
                  <td className={num}>
                    {formatNumber(rows.reduce((n, r) => n + r.deals, 0))}
                  </td>
                  <td className={num}>
                    {money(
                      rows.reduce((n, r) => n + (r.value ?? 0), 0),
                      "USD",
                    )}
                  </td>
                  {stages.map((s) => (
                    <td key={s.stage} className={num}>
                      {formatNumber(total(s.stage))}
                    </td>
                  ))}
                  <td className={num}>
                    {formatNumber(rows.reduce((n, r) => n + r.past_limit, 0))}
                  </td>
                  <td className={num}>
                    {formatNumber(rows.reduce((n, r) => n + r.moved, 0))}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        ) : (
          <p className="text-fg-muted">No open deals.</p>
        )}
        <p className="text-xs text-fg-muted">
          A stall limit is set in business days; it is shown here in calendar
          days (two more for every five). Pipeline value is in each deal's own
          amount, shown as dollars when mixed.
        </p>
      </CardBody>
    </Card>
  );
}
