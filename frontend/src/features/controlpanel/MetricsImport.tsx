import { useState } from "react";

import { useControlImportMetrics } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { MetricImportResult } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { problem, useRefreshPlan } from "./forms";

const LABEL = { new: "Will be stored", duplicate: "Already stored", bad: "Can't be read" } as const;

/** Import outside-tool numbers from a CSV (source, key, value, as_of; optional unit, motion, note). A dry run first: nothing is stored until Store is pressed. */
export function MetricsImport({ onClose }: { onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<MetricImportResult | null>(null);
  const send = useControlImportMetrics();
  const refresh = useRefreshPlan();

  const run = (dryRun: boolean) => {
    if (!file) return;
    send.mutate(
      { data: { file: file as unknown as string, dry_run: dryRun } },
      {
        onSuccess: (out) => {
          setResult(out);
          if (!dryRun) {
            toast.success(`Stored ${out.added} numbers`);
            void refresh();
          }
        },
        onError: (e) => toast.error(problem(e, "Couldn't read that file.")),
      },
    );
  };
  const done = result && !result.dry_run;
  const shown = (result?.rows ?? []).filter((r) => r.status !== "new").slice(0, 50);

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Import numbers" description="Headings: source, key, value, as_of (a date), and optionally unit, motion, note. Check the file first; nothing is stored until you press Store." footer={<Button onClick={onClose}>Done</Button>}>
      <div className="flex flex-col gap-3">
        <Field label="CSV file">
          <Input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); }} />
        </Field>
        <span className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" disabled={!file || send.isPending} onClick={() => run(true)}>Check file</Button>
          {result?.dry_run && result.added > 0 ? <Button size="sm" disabled={send.isPending} onClick={() => run(false)}>Store {result.added} numbers</Button> : null}
        </span>
        {result ? (
          <p role="status" className="text-sm">
            {done ? "Stored" : "Checked"}: {result.rows_total} rows. {result.added} {done ? "stored" : "will be stored"}, {result.duplicates} already stored, {result.bad} can't be read.
          </p>
        ) : null}
        {shown.length ? (
          <ul className="flex flex-col gap-1 text-xs text-fg-muted">
            {shown.map((r) => (
              <li key={r.line}>
                Line {r.line}{r.metric_key ? ` (${r.metric_key})` : ""}: {LABEL[r.status as keyof typeof LABEL] ?? r.status}{r.reason ? `. ${r.reason}` : ""}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </Dialog>
  );
}
