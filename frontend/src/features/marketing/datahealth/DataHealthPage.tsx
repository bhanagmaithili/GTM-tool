import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, HeartPulse } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import { apiFetch } from "@/shared/api/http";
import { formatDate, formatNumber } from "@/shared/lib/format";
import { Button, Card, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Toolbar } from "@/shared/ui";
import { FeedbackTab } from "./FeedbackTab";

/** GET /api/v2/intake/leads/data-health (gtm/modules/intake/data_health.py), hand-typed until the generated client is regenerated on the assembled tip. */
interface ChannelHealth {
  channel: string;
  group: string;
  leads: number;
  without_click_id: number | null;
  without_utms: number | null;
}
interface DataHealth {
  days: number;
  since: string;
  total: number;
  channels: ChannelHealth[];
  to_fix: { title: string; detail: string }[];
}

const MINUTE = 60_000;
const missing = (n: number | null, of: number) => (n === null ? <span className="text-fg-muted">n/a</span> : n === 0 ? "0" : <span className="font-medium text-danger">{formatNumber(n)} of {formatNumber(of)}</span>);

/** Marketing > Workflows > Data health: of the last week's leads, how many paid-channel leads carry the click ID and UTMs the channel should send, and what to fix at the source. Read-only; for marketing admins. */
export default function DataHealthPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "feedback" ? "feedback" : "inputs";
  const { data, isLoading, error } = useQuery({ queryKey: ["intake", "data-health"], queryFn: () => apiFetch<DataHealth>("/api/v2/intake/leads/data-health"), staleTime: MINUTE }); // everyone in Marketing reads; the server refuses anyone else
  return (
    <Page>
      <PageHeader
        icon={<IconMark><HeartPulse /></IconMark>}
        eyebrow={
          <Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <ArrowLeft className="size-3.5" /> Back
          </Link>
        }
        title="Data health"
        description="Is the lead data complete enough to trust the numbers and send events back to the ad platforms? Fixes are made at the source."
      />
      <Toolbar>
        <Button size="sm" variant={tab === "inputs" ? "primary" : "secondary"} onClick={() => setParams({})}>Inputs</Button>
        <Button size="sm" variant={tab === "feedback" ? "primary" : "secondary"} onClick={() => setParams({ tab: "feedback" })}>Feedback</Button>
      </Toolbar>
      {tab === "feedback" ? (
        <FeedbackTab />
      ) : error ? (
        <ErrorState title="Data health could not be loaded" />
      ) : isLoading || !data ? (
        <Skeleton className="h-48" />
      ) : (
        <div className="flex flex-col gap-4 p-4 md:p-6">
          <Card>
            <div className="border-b border-line-subtle px-4 py-2.5">
              <h2 className="text-sm font-medium">By channel</h2>
              <p className="text-xs text-fg-muted">Leads from the last {data.days} days (since {formatDate(data.since)}): {formatNumber(data.total)} in all. Only paid channels are expected to send a click ID and UTMs.</p>
            </div>
            {data.channels.length ? (
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-fg-muted">
                    <th className="px-4 py-2 font-normal">Channel</th>
                    <th className="px-2 py-2 text-right font-normal">Leads</th>
                    <th className="px-2 py-2 text-right font-normal">Without a click ID</th>
                    <th className="px-4 py-2 text-right font-normal">Without UTMs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-subtle">
                  {data.channels.map((row) => (
                    <tr key={`${row.group}|${row.channel}`}>
                      <td className="px-4 py-2"><span className="font-medium">{row.channel}</span>{row.group ? <span className="ml-2 text-xs text-fg-muted">{row.group}</span> : null}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{formatNumber(row.leads)}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{missing(row.without_click_id, row.leads)}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{missing(row.without_utms, row.leads)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <EmptyState title="No leads in the last 7 days" />
            )}
          </Card>
          <section aria-label="To fix at the source" className="mt-6">
            <h2 className="mb-2 text-sm font-medium">To fix at the source</h2>
            {data.to_fix.length ? (
              <div className="space-y-2">
                {data.to_fix.map((item) => (
                  <Card key={item.title}>
                    <div className="px-4 py-3">
                      <p className="text-sm font-medium">{item.title}</p>
                      <p className="text-xs text-fg-muted">{item.detail}</p>
                    </div>
                  </Card>
                ))}
              </div>
            ) : (
              <p className="text-sm text-fg-muted">Nothing to fix: every paid lead this week has its click ID and UTMs.</p>
            )}
          </section>
        </div>
      )}
    </Page>
  );
}
