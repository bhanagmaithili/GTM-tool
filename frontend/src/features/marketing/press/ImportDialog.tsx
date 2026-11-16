import { useQueryClient } from "@tanstack/react-query";
import { useState, type ChangeEvent } from "react";

import type { PressImportResult } from "@/shared/api/generated/model";
import { getListPressTargetsQueryKey } from "@/shared/api/generated/press-targets/press-targets";
import { apiFetch, isApiError } from "@/shared/api/http";
import { Badge, Button, Dialog, toast } from "@/shared/ui";

const send = (file: File, dryRun: boolean) => {
  const body = new FormData();
  body.append("file", file);
  return apiFetch<PressImportResult>(`/api/v2/press-targets/import?dry_run=${dryRun}`, { method: "POST", body });
};

const TONE = { create: "success", skip: "neutral", refuse: "warning" } as const;

/** Load a list from CSV. The first step is always a dry run: what would be created, skipped (already on the list) or refused, row by row. Existing rows are never changed. */
export function ImportDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<PressImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const check = async (event: ChangeEvent<HTMLInputElement>) => {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (!picked) return;
    setBusy(true);
    setDone(false);
    try {
      setResult(await send(picked, true));
      setFile(picked);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That file didn't open");
    } finally {
      setBusy(false);
    }
  };
  const apply = async () => {
    if (!file) return;
    setBusy(true);
    try {
      setResult(await send(file, false));
      setDone(true);
      void queryClient.invalidateQueries({ queryKey: getListPressTargetsQueryKey() });
      toast.success("Imported");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The import didn't run");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title="Import a list from CSV"
      description="Columns: name, outlet (both needed), kind, status, owner (CRM email), last_contact (YYYY-MM-DD), notes. You see a dry run first; rows already on the list are skipped, never changed."
      footer={
        <>
          <Button onClick={onClose}>{done ? "Close" : "Cancel"}</Button>
          {result && !done ? (
            <Button variant="primary" loading={busy} disabled={result.create === 0} onClick={() => void apply()}>
              {`Import ${result.create} new`}
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <label className="flex flex-wrap items-center gap-2">
          <span className="text-fg-muted">Choose a .csv file</span>
          <input type="file" accept=".csv,text/csv" disabled={busy} onChange={(event) => void check(event)} aria-label="Upload a CSV file" />
        </label>
        {result ? (
          <div className="flex flex-col gap-2" aria-live="polite">
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-fg">{done ? "Done" : "Dry run, nothing saved yet"}</span>
              <Badge tone="success">{result.create} {done ? "created" : "to create"}</Badge>
              <Badge tone="neutral">{result.skip} skipped</Badge>
              <Badge tone="warning">{result.refuse} refused</Badge>
            </p>
            <ul className="max-h-64 divide-y divide-line-subtle overflow-auto rounded-md border border-border">
              {result.rows.map((row) => (
                <li key={row.row} className="flex flex-wrap items-center gap-2 px-3 py-1.5">
                  <Badge tone={TONE[row.action]}>{row.action}</Badge>
                  <span className="text-fg-muted">Row {row.row}</span>
                  <span className="break-words">{[row.name, row.outlet].filter(Boolean).join(" at ") || "(empty)"}</span>
                  {row.reason ? <span className="text-fg-muted">{row.reason}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
