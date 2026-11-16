import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Field, Input } from "@/shared/ui";
import { MetricsUpload } from "./MetricsUpload";
import { useAssetChoices, useMetricsSummary, useWriteMetrics, type SummaryMetric } from "./metricsApi";

const SHOWN: [string, string, string][] = [
  ["search_console", "clicks", "Search clicks"],
  ["search_console", "impressions", "Impressions"],
  ["linkedin", "reactions", "Reactions"],
  ["manual", "inbound_messages", "Messages"],
];

/** The number for one column of the strip, or a dash. */
export function pick(metrics: SummaryMetric[], source: string, metric: string): string {
  const found = metrics.find((m) => m.source === source && m.metric === metric);
  return found ? Number(found.value).toLocaleString() : "-";
}

const monday = () => {
  const now = new Date();
  now.setDate(now.getDate() - ((now.getDay() + 6) % 7));
  return now.toISOString().slice(0, 10);
};

function Entry({ assetId }: { assetId: string }) {
  const { weekly, inbound } = useWriteMetrics(assetId);
  const [week, setWeek] = useState(monday());
  const [metric, setMetric] = useState("");
  const [value, setValue] = useState("");
  const [count, setCount] = useState("");
  const [note, setNote] = useState("");
  return (
    <div className="grid gap-3 bg-surface-subtle px-4 py-3 md:grid-cols-2">
      <form
        className="grid grid-cols-[auto_1fr_1fr_auto] items-end gap-2"
        aria-label="Weekly numbers"
        onSubmit={(event) => {
          event.preventDefault();
          weekly.mutate({ weekStart: week, metric, value }, { onSuccess: () => { setMetric(""); setValue(""); } });
        }}
      >
        <Field label="Week">
          <Input type="date" value={week} onChange={(event) => setWeek(event.target.value)} />
        </Field>
        <Field label="Metric">
          <Input value={metric} onChange={(event) => setMetric(event.target.value)} placeholder="newsletter opens" />
        </Field>
        <Field label="Value">
          <Input type="number" value={value} onChange={(event) => setValue(event.target.value)} />
        </Field>
        <Button type="submit" size="sm" disabled={!metric.trim() || value === "" || weekly.isPending}>
          Save week
        </Button>
      </form>
      <form
        className="grid grid-cols-[6rem_1fr_auto] items-end gap-2"
        aria-label="Inbound messages"
        onSubmit={(event) => {
          event.preventDefault();
          inbound.mutate({ count: Number(count), note }, { onSuccess: () => { setCount(""); setNote(""); } });
        }}
      >
        <Field label="Messages">
          <Input type="number" min={1} value={count} onChange={(event) => setCount(event.target.value)} />
        </Field>
        <Field label="Note">
          <Input value={note} onChange={(event) => setNote(event.target.value)} placeholder="two DMs, one from a CFO" />
        </Field>
        <Button type="submit" size="sm" disabled={!(Number(count) >= 1) || inbound.isPending}>
          Log
        </Button>
      </form>
    </div>
  );
}

/** Metrics strip under the assets list: last 8 weeks per asset, the upload, and typed-in numbers. Marketing roles and admins; anyone else sees nothing. */
export function AssetMetrics() {
  const summary = useMetricsSummary(8);
  const choices = useAssetChoices();
  const [uploading, setUploading] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  if (summary.isError && (!(summary.error instanceof ApiError) || summary.error.status === 403)) return null;
  const byAsset = new Map((summary.data?.assets ?? []).map((a) => [a.asset_id, a.metrics]));
  const rows = choices.data ?? [];

  return (
    <section className="border-t border-line-subtle" aria-label="Asset metrics">
      <div className="flex items-center justify-between px-4 py-2">
        <h3 className="text-sm font-medium">Asset metrics, last 8 weeks</h3>
        <Button size="sm" variant="ghost" onClick={() => setUploading((on) => !on)}>
          {uploading ? "Close upload" : "Upload metrics"}
        </Button>
      </div>
      {uploading ? <MetricsUpload /> : null}
      {rows.length ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[32rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-xs text-fg-muted">
                <th className="px-4 py-2 text-left font-medium">Asset</th>
                {SHOWN.map(([, , label]) => (
                  <th key={label} className="px-2 py-2 text-right font-medium">
                    {label}
                  </th>
                ))}
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {rows.map((asset) => {
                const metrics = byAsset.get(asset.id) ?? [];
                return (
                  <AssetMetricsRow key={asset.id} title={asset.title} metrics={metrics} open={open === asset.id} toggle={() => setOpen(open === asset.id ? null : asset.id)} id={asset.id} />
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}

function AssetMetricsRow({ id, title, metrics, open, toggle }: { id: string; title: string; metrics: SummaryMetric[]; open: boolean; toggle: () => void }) {
  return (
    <>
      <tr>
        <td className="max-w-[16rem] truncate px-4 py-2" title={title}>
          {title}
        </td>
        {SHOWN.map(([source, metric, label]) => (
          <td key={label} className="px-2 py-2 text-right tabular-nums">
            {pick(metrics, source, metric)}
          </td>
        ))}
        <td className="px-4 py-2 text-right">
          <Button size="sm" variant="ghost" onClick={toggle} aria-expanded={open}>
            {open ? "Hide" : "Add numbers"}
          </Button>
        </td>
      </tr>
      {open ? (
        <tr>
          <td colSpan={SHOWN.length + 2} className="p-0">
            <Entry assetId={id} />
          </td>
        </tr>
      ) : null}
    </>
  );
}
