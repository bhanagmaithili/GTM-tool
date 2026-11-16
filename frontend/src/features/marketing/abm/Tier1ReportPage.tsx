import { ChevronLeft, ChevronRight, Download, Table2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { exportCoverage, useGetCoverage } from "@/shared/api/generated/marketing-abm/marketing-abm";
import { isApiError } from "@/shared/api/http";
import { datedFilename, downloadBlob } from "@/shared/lib/csv";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag, toast } from "@/shared/ui";

const DAY = 86_400_000;
const iso = (date: Date) => date.toISOString().slice(0, 10);
const shift = (day: string, weeks: number) => iso(new Date(new Date(`${day}T00:00:00Z`).getTime() + weeks * 7 * DAY));
const ROLE = (value: string) => value.replace(/_/g, " ");

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <div className="text-sm text-fg-muted">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{formatNumber(value)}</div>
    </div>
  );
}

/** Weekly Tier 1 coverage (G-20): per Tier 1 account the week's touches, replies, meetings and intent signals, read from the same timelines as the account page. Read only. */
export default function Tier1ReportPage() {
  const [day, setDay] = useState<string | undefined>(undefined); // undefined: this week
  const query = useGetCoverage(day ? { week: day } : undefined, { query: { retry: false } });
  const report = query.data;
  const thisWeek = !day;
  const move = (weeks: number) => setDay(shift(report?.week ?? iso(new Date()), weeks));

  const download = async () => {
    try {
      downloadBlob(datedFilename(`tier-1-coverage-${report?.week ?? "week"}`), new Blob(["﻿", await exportCoverage(report ? { week: report.week } : undefined)], { type: "text/csv;charset=utf-8" }));
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't download");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Table2 />
          </IconMark>
        }
        title="Tier 1 coverage report"
        description="Each Tier 1 account's touches, replies, meetings and intent signals for the week, from the same timelines as the account page."
      />
      <div className="flex flex-col gap-5 px-4 py-5 md:px-6">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" aria-label="Previous week" onClick={() => move(-1)} disabled={!report}>
            <ChevronLeft />
          </Button>
          <span className="min-w-0 text-sm font-medium" aria-live="polite">
            {report ? `${formatDay(report.week)} to ${formatDay(report.week_end)}` : "This week"}
          </span>
          <Button size="sm" variant="secondary" aria-label="Next week" onClick={() => move(1)} disabled={!report}>
            <ChevronRight />
          </Button>
          {thisWeek ? null : (
            <Button size="sm" variant="ghost" onClick={() => setDay(undefined)}>
              This week
            </Button>
          )}
          <Button size="sm" variant="secondary" className="sm:ml-auto" onClick={() => void download()} disabled={!report}>
            <Download /> Export
          </Button>
        </div>

        {query.isError ? (
          <ErrorState title="Couldn't load the report" action={<Button onClick={() => void query.refetch()}>Try again</Button>} />
        ) : query.isLoading || !report ? (
          <Skeleton className="h-40" />
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              <Count label="Touches" value={report.touches} />
              <Count label="Replies" value={report.replies} />
              <Count label="Meetings" value={report.meetings} />
              <Count label="Intent signals" value={report.signals} />
              <Count label="Accounts with nothing" value={report.untouched} />
            </div>
            <Card>
              <CardHeader title={`${formatNumber(report.rows.length)} Tier 1 accounts`} />
              <CardBody className="p-0">
                {report.rows.length === 0 ? (
                  <EmptyState title="No Tier 1 accounts yet" description="Marketing adds them on the Marketing home, in the ABM hunt list." />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead className="text-left text-xs text-fg-muted">
                        <tr>
                          <th className="px-4 py-2 font-medium">Account</th>
                          <th className="px-3 py-2 text-right font-medium">Touches</th>
                          <th className="px-3 py-2 text-right font-medium">Replies</th>
                          <th className="px-3 py-2 text-right font-medium">Meetings</th>
                          <th className="px-3 py-2 text-right font-medium">Signals</th>
                          <th className="px-4 py-2 font-medium">Roles in touch</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {report.rows.map((row) => (
                          <tr key={row.account_id}>
                            <td className="max-w-[14rem] px-4 py-2 font-medium break-words">
                              <Link to={`/accounts/${row.account_id}`} className="hover:underline">
                                {row.name}
                              </Link>
                            </td>
                            <td className="px-3 py-2 text-right tabular-nums">{row.touches}</td>
                            <td className="px-3 py-2 text-right tabular-nums">{row.replies}</td>
                            <td className="px-3 py-2 text-right tabular-nums">{row.meetings}</td>
                            <td className="px-3 py-2 text-right tabular-nums">{row.signals}</td>
                            <td className="min-w-[12rem] px-4 py-2">
                              <div className="flex flex-wrap gap-1">
                                {row.roles_touched.map((role) => (
                                  <Tag key={role} color="green">
                                    {ROLE(role)}
                                  </Tag>
                                ))}
                                {row.roles_missing.map((role) => (
                                  <Tag key={role} color="amber">
                                    No {ROLE(role)}
                                  </Tag>
                                ))}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardBody>
            </Card>
          </>
        )}
      </div>
    </Page>
  );
}
