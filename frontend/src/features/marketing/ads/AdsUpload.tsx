import { Megaphone, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { Badge, Button, Card, CardHeader, EmptyState } from "@/shared/ui";
import { ApiError } from "@/shared/api/http";
import { useAdExport, useAdExports, useUploadAdExport, type AdExportTotals } from "./adsApi";

const PLATFORM = { linkedin: "LinkedIn", reddit: "Reddit" } as const;
const day = (value: string | null) => (value ? new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "?");
const money = (currency: string, amount: string) => `${currency} ${Number(amount).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** One line per currency: different currencies are never added together. */
export function spendLines(totals: AdExportTotals): string[] {
  return Object.entries(totals.by_currency ?? {}).map(([currency, t]) => money(currency, t.spend));
}

/** Upload a LinkedIn Campaign Manager or Reddit Ads CSV; marketing and admins only (the server says 403 to anyone else, and then nothing shows). */
export function AdsUpload() {
  const list = useAdExports();
  const upload = useUploadAdExport();
  const input = useRef<HTMLInputElement>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const detail = useAdExport(picked);

  if (list.isError && list.error instanceof ApiError && list.error.status === 403) return null;
  const rows = list.data ?? [];
  const open = detail.data;
  const errors = open?.totals.errors ?? [];

  const choose = (file: File | undefined) => {
    if (!file) return;
    setProblem(null);
    setMessage(null);
    upload.mutate(file, {
      onSuccess: (done) => {
        setMessage(done.message);
        setPicked(done.export.id);
      },
      onError: (error) => setProblem(error instanceof Error ? error.message : "That upload did not work."),
    });
    if (input.current) input.current.value = "";
  };

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Megaphone aria-hidden className="size-4 text-fg-muted" /> Ads exports
          </span>
        }
        actions={
          <>
            <input ref={input} type="file" accept=".csv,text/csv" hidden aria-label="Ads export file" onChange={(event) => choose(event.target.files?.[0])} />
            <Button size="sm" onClick={() => input.current?.click()} disabled={upload.isPending}>
              <Upload /> {upload.isPending ? "Uploading" : "Upload export"}
            </Button>
          </>
        }
      />
      {message ? <p role="status" className="border-b border-line-subtle px-4 py-2 text-sm">{message}</p> : null}
      {problem ? <p role="alert" className="border-b border-line-subtle px-4 py-2 text-sm text-danger">{problem}</p> : null}
      {!rows.length ? (
        <EmptyState title="No ads exports yet" description="Upload the CSV from LinkedIn Campaign Manager or Reddit Ads." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[28rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-xs text-fg-muted">
                <th className="px-4 py-2 text-left font-medium">Period</th>
                <th className="px-2 py-2 text-left font-medium">Platform</th>
                <th className="px-2 py-2 text-right font-medium">Spend</th>
                <th className="px-4 py-2 text-right font-medium">Review</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {rows.map((row) => (
                <tr key={row.id} className="cursor-pointer hover:bg-surface-subtle" onClick={() => setPicked(row.id)} aria-selected={row.id === picked}>
                  <td className="px-4 py-2">
                    {day(row.period_from)} to {day(row.period_to)}
                    <div className="text-xs text-fg-muted">{row.file_name}</div>
                  </td>
                  <td className="px-2 py-2">{PLATFORM[row.platform]}</td>
                  <td className="px-2 py-2 text-right tabular-nums">
                    {spendLines(row.totals).map((line) => (
                      <div key={line}>{line}</div>
                    ))}
                  </td>
                  <td className="px-4 py-2 text-right">{row.has_review ? <Badge tone="success">Reviewed</Badge> : <span className="text-xs text-fg-muted">Not reviewed</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open ? (
        <div className="space-y-3 border-t border-line-subtle p-4 text-sm" aria-label="Export result">
          <div className="font-medium">
            {PLATFORM[open.platform]}, {day(open.period_from)} to {day(open.period_to)}
          </div>
          <ul className="grid gap-1">
            {Object.entries(open.totals.by_currency ?? {}).map(([currency, t]) => (
              <li key={currency} className="tabular-nums">
                {money(currency, t.spend)}: {t.impressions.toLocaleString()} impressions, {t.clicks.toLocaleString()} clicks, {t.conversions.toLocaleString()} conversions
              </li>
            ))}
          </ul>
          {open.review ? <pre className="whitespace-pre-wrap rounded-md bg-surface-subtle p-3 text-xs">{JSON.stringify(open.review, null, 2)}</pre> : <p className="text-fg-muted">Review not started for this export.</p>}
          {errors.length ? (
            <div>
              <div className="font-medium">{errors.length} {errors.length === 1 ? "row" : "rows"} could not be read</div>
              <ul className="mt-1 list-disc pl-5 text-fg-muted">
                {errors.map((bad) => (
                  <li key={bad.line}>
                    Line {bad.line}: {bad.reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
