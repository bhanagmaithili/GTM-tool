import { useState } from "react";

import { useControlChannelPages } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanPageRow } from "@/shared/api/generated/model";
import { formatDay, formatNumber } from "@/shared/lib/format";

const num = (v: number | null | undefined) => (v == null ? "—" : formatNumber(v));  // null = no synced number; 0 is a real zero and shows as 0
const pos = (v: number | null | undefined) => (v == null ? "—" : v.toFixed(1));

function Pages({ channelId }: { channelId: string }) {
  const { data, isLoading, isError } = useControlChannelPages(channelId);
  if (isLoading) return <p className="text-xs text-fg-muted">Loading pages…</p>;
  if (isError || !data) return <p role="alert" className="text-xs text-danger">The pages could not be loaded.</p>;
  if (!data.pages.length) return <p className="text-xs text-fg-muted">{data.reason ?? "No pages registered for this channel yet."}</p>;
  return (
    <div className="flex min-w-0 flex-col gap-2 text-xs">
      <p className="text-fg-muted">
        {data.week_start ? `Search Console week of ${formatDay(data.week_start)}, as of ${formatDay(data.as_of)}. ` : "No synced week yet. "}
        {data.total_nonbrand_clicks != null ? <span className="font-medium text-fg">Non-brand clicks, all pages: {formatNumber(data.total_nonbrand_clicks)}</span> : null}
      </p>
      <table className="hidden w-full text-left md:table" aria-label="Pages of this channel">
        <thead className="text-fg-muted"><tr><th className="py-1 pr-3 font-medium">Page</th><th className="px-2 py-1 text-right font-medium">Non-brand clicks</th><th className="px-2 py-1 text-right font-medium">Non-brand impressions</th><th className="px-2 py-1 text-right font-medium">All clicks</th><th className="py-1 pl-2 text-right font-medium">Position</th></tr></thead>
        <tbody>{data.pages.map((p) => (
          <tr key={p.asset_id} className="border-t border-border">
            <td className="py-1.5 pr-3">{p.url ? <a href={p.url} target="_blank" rel="noreferrer" className="hover:underline">{p.title}</a> : p.title}</td>
            <td className="px-2 py-1.5 text-right tabular-nums">{num(p.nonbrand_clicks)}</td><td className="px-2 py-1.5 text-right tabular-nums">{num(p.nonbrand_impressions)}</td>
            <td className="px-2 py-1.5 text-right tabular-nums">{num(p.clicks)}</td><td className="py-1.5 pl-2 text-right tabular-nums">{pos(p.position)}</td>
          </tr>))}</tbody>
      </table>
      <ul className="flex flex-col gap-2 md:hidden" aria-label="Pages of this channel (cards)">{data.pages.map((p: PlanPageRow) => (
        <li key={p.asset_id} className="rounded-md border border-border p-2">
          <p className="font-medium text-fg">{p.url ? <a href={p.url} target="_blank" rel="noreferrer" className="hover:underline">{p.title}</a> : p.title}</p>
          <dl className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 text-fg-muted">
            <dt>Non-brand clicks</dt><dd className="text-right tabular-nums text-fg">{num(p.nonbrand_clicks)}</dd>
            <dt>Non-brand impressions</dt><dd className="text-right tabular-nums text-fg">{num(p.nonbrand_impressions)}</dd>
            <dt>All clicks</dt><dd className="text-right tabular-nums text-fg">{num(p.clicks)}</dd>
            <dt>Position</dt><dd className="text-right tabular-nums text-fg">{pos(p.position)}</dd>
          </dl>
        </li>))}
      </ul>
    </div>
  );
}

/** "Pages" under a page channel's name: opens each registered page with its latest synced Search Console week. Loads only when opened; read-only. */
export function PagesToggle({ channelId }: { channelId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-1 flex min-w-0 flex-col gap-1.5 font-normal">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="min-h-8 self-start text-left text-xs text-primary hover:underline">{open ? "Hide pages" : "Show pages"}</button>
      {open ? <Pages channelId={channelId} /> : null}
    </div>
  );
}
