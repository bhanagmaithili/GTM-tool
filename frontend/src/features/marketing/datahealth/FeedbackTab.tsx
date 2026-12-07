import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { apiFetch } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Card, ErrorState, Skeleton, Tag } from "@/shared/ui";

/** GET /api/v2/platform-sends/feedback (gtm/modules/platform_sends/feedback.py), hand-typed until the generated client is regenerated. */
interface PlatformFeedback {
  key: string;
  label: string;
  connected: boolean;
  built: number;
  sent: number;
  failed: number;
  waiting: number;
  accepted: number | null;
  matched: number | null;
  platform_conversions: string | null;
  crm_mqls: number;
}
interface Feedback {
  week_start: string;
  week_end: string;
  platforms: PlatformFeedback[];
  budget: { approved: number; done: number; not_done: number };
  pushed: { pushed: number; accepted: number; sent_back: number; reached_sql: number };
  gaps: { title: string; detail: string; link: string }[];
}

const blank = (n: number | string | null) => (n === null ? <span className="text-fg-muted" title="The platform does not report this to the CRM yet">n/a</span> : String(Number(n)));

/** Data health > Feedback: the Monday check for the week before. Per platform what was built, sent, failed or left waiting, the platform's conversions beside the CRM's MQLs; budget changes approved against done; the people pushed to sales. Read only. */
export function FeedbackTab() {
  const { data, error } = useQuery({ queryKey: ["platform-sends", "feedback"], queryFn: () => apiFetch<Feedback>("/api/v2/platform-sends/feedback", { method: "GET" }), staleTime: 60_000 });
  if (error) return <ErrorState title="The feedback check could not be loaded" />;
  if (!data) return <Skeleton className="h-48" />;
  return (
    <div className="flex flex-col gap-4 p-4 md:p-6">
      <p className="text-sm text-fg-muted">The week of {formatDate(data.week_start)} to {formatDate(data.week_end)}, Indian days. Platform conversions use each platform's own counting, so they rarely equal the CRM's MQLs.</p>
      <Card>
        <div className="border-b border-line-subtle px-4 py-2.5"><h2 className="text-sm font-medium">Events sent back, by platform</h2></div>
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-fg-muted"><th className="px-4 py-2 font-normal">Platform</th><th className="px-2 font-normal">Built</th><th className="px-2 font-normal">Sent</th><th className="px-2 font-normal">Failed</th><th className="px-2 font-normal">Waiting over 2 days</th><th className="px-2 font-normal">Accepted</th><th className="px-2 font-normal">Matched</th><th className="px-2 font-normal">Platform conversions</th><th className="px-4 font-normal">CRM MQLs</th></tr></thead>
          <tbody className="divide-y divide-line-subtle">
            {data.platforms.map((p) => (
              <tr key={p.key}>
                <td className="px-4 py-2 font-medium">{p.label}{p.connected ? "" : <span className="ml-2 text-xs text-fg-muted">not connected</span>}</td>
                <td className="px-2 tabular-nums">{p.built}</td><td className="px-2 tabular-nums">{p.sent}</td><td className="px-2 tabular-nums">{p.failed}</td><td className="px-2 tabular-nums">{p.waiting}</td>
                <td className="px-2">{blank(p.accepted)}</td><td className="px-2">{blank(p.matched)}</td><td className="px-2 tabular-nums">{blank(p.platform_conversions)}</td><td className="px-4 tabular-nums">{p.crm_mqls}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <div className="grid gap-4 sm:grid-cols-2">
        <Card className="p-4"><h2 className="text-sm font-medium">Budget changes</h2><p className="text-sm">{data.budget.approved} approved, {data.budget.done} done in the platform, {data.budget.not_done} approved and not done after 3 days.</p></Card>
        <Card className="p-4"><h2 className="text-sm font-medium">Pushed to sales</h2><p className="text-sm">{data.pushed.pushed} pushed, {data.pushed.accepted} accepted by an SDR, {data.pushed.sent_back} sent back, {data.pushed.reached_sql} reached SQL.</p></Card>
      </div>
      <section aria-label="Gaps">
        <h2 className="mb-2 text-sm font-medium">Gaps to look at</h2>
        {data.gaps.length ? (
          <div className="space-y-2">{data.gaps.map((g) => <Card key={g.title}><Link to={g.link} className="block px-4 py-3 hover:bg-surface-muted"><p className="text-sm font-medium"><Tag color="amber">Gap</Tag> {g.title}</p><p className="text-xs text-fg-muted">{g.detail}</p></Link></Card>)}</div>
        ) : <p className="text-sm text-fg-muted">No gaps: every event was sent, and the numbers line up.</p>}
      </section>
    </div>
  );
}
