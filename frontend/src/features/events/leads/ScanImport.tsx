import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { apiFetch, isApiError } from "@/shared/api/http";
import { Button, Card, CardBody, CardHeader, toast } from "@/shared/ui";

export interface ScanImportResult {
  event: string;
  dry_run: boolean;
  rows: number;
  new: number;
  already_here: number;
  in_file_twice: number;
  bad: number;
  matched: number;
  not_in_crm: number;
  not_in_crm_rows: { row: number; person: string; company?: string | null; email?: string | null }[];
  notes: { row: number; reason: string }[];
  kept_out: string[];
}

/** The organiser's badge-scan file into this event's leads. Always checked first (a dry run that writes nothing), then imported on a second click. Nothing is sent. */
export function ScanImport({ eventId, onClose }: { eventId: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [checked, setChecked] = useState<ScanImportResult | null>(null);
  const [done, setDone] = useState<ScanImportResult | null>(null);
  const send = useMutation({
    mutationFn: ({ f, dry }: { f: File; dry: boolean }) => {
      const body = new FormData();
      body.append("file", f);
      return apiFetch<ScanImportResult>(`/api/v2/events/${eventId}/scan-import?dry_run=${dry}`, { method: "POST", body });
    },
    onSuccess: (result) => {
      if (result.dry_run) setChecked(result);
      else {
        setDone(result);
        void queryClient.invalidateQueries({ queryKey: ["/api/v2/events", eventId] });
      }
    },
    onError: (problem) => toast.error(isApiError(problem) ? problem.message : "That file couldn't be read."),
  });
  const shown = done ?? checked;
  return (
    <Card data-tour="event-scan-import">
      <CardHeader title="Import the organiser's scan file" actions={<Button size="xs" variant="ghost" onClick={onClose}>Close</Button>} />
      <CardBody className="flex min-w-0 flex-col gap-3 text-sm">
        <p className="text-fg-muted">A CSV of badge scans. It is checked first and nothing is saved until you import. Each scan becomes a lead tagged with this event; a scan whose company is not in the CRM is listed so someone can add it. Nothing is sent.</p>
        <div className="flex flex-wrap items-center gap-2">
          <input ref={input} type="file" accept=".csv,.tsv,text/csv" aria-label="Scan file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setChecked(null); setDone(null); }} />
          <Button size="sm" variant="secondary" disabled={!file || send.isPending} onClick={() => file && send.mutate({ f: file, dry: true })}>Check the file</Button>
          {checked && !done && checked.new > 0 && file ? <Button size="sm" disabled={send.isPending} onClick={() => send.mutate({ f: file, dry: false })}>{`Import ${checked.new} ${checked.new === 1 ? "lead" : "leads"}`}</Button> : null}
        </div>
        {shown ? (
          <div className="flex min-w-0 flex-col gap-2" role="status" data-testid="scan-import-result">
            <p className="font-medium">{done ? `Imported ${shown.new} ${shown.new === 1 ? "lead" : "leads"}.` : "Checked. Nothing is saved yet."}</p>
            <p className="text-fg-muted">{`${shown.rows} rows: ${shown.new} new, ${shown.already_here} already here, ${shown.in_file_twice} twice in the file, ${shown.bad} skipped. Of the new ones, ${shown.matched} match an account and ${shown.not_in_crm} are not in the CRM.`}</p>
            {shown.notes.length ? <ul className="list-disc pl-5 text-xs text-fg-muted">{shown.notes.slice(0, 10).map((n) => <li key={n.row}>{`Row ${n.row}: ${n.reason}`}</li>)}</ul> : null}
            {shown.not_in_crm_rows.length ? (
              <div className="min-w-0">
                <h4 className="text-xs font-medium text-fg-muted">Scans not in the CRM</h4>
                <ul className="divide-y divide-line-subtle rounded-md border border-line-subtle">
                  {shown.not_in_crm_rows.map((r) => <li key={r.row} className="min-w-0 break-words px-3 py-1.5">{[r.person, r.company, r.email].filter(Boolean).join(" · ")}</li>)}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}
