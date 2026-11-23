import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { apiBlob, apiFetch, isApiError } from "@/shared/api/http";
import { downloadBlob } from "@/shared/lib/csv";
import { Button, Card, CardBody, CardHeader, toast } from "@/shared/ui";

export interface CsvLine {
  row: number;
  outcome: "new" | "repeat_in_file" | "already_event_lead" | "invalid";
  person?: string | null;
  email?: string | null;
  company?: string | null;
  note?: string | null;
  account?: string | null;
  contact?: string | null;
}
export interface CsvUploadResult {
  event: string;
  dry_run: boolean;
  rows: number;
  new: number;
  repeat_in_file: number;
  already_event_lead: number;
  invalid: number;
  matches_account: number;
  matches_contact: number;
  tag: string;
  tagged_accounts: number;
  tagged_contacts: number;
  lines: CsvLine[];
  lines_shown_of: number;
  ignored_columns: string[];
  message?: string | null;
}

const WORDS: Record<CsvLine["outcome"], string> = { new: "New", repeat_in_file: "Repeat in file", already_event_lead: "Already a lead", invalid: "Can't be taken" };

/** Booth capture has no lead scanning: the team scans with a free tool and uploads its CSV here. Always checked first (a dry run that writes nothing), then added on a second click. Nothing is sent. */
export function CsvUpload({ eventId, eventName }: { eventId: string; eventName: string }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [checked, setChecked] = useState<CsvUploadResult | null>(null);
  const [done, setDone] = useState<CsvUploadResult | null>(null);
  const send = useMutation({
    mutationFn: ({ f, dry }: { f: File; dry: boolean }) => {
      const body = new FormData();
      body.append("file", f);
      return apiFetch<CsvUploadResult>(`/api/v2/events/${eventId}/csv-upload?dry_run=${dry}`, { method: "POST", body });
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
  const template = async () => {
    try {
      downloadBlob("event-leads-template.csv", await apiBlob("/api/v2/events/during/csv-template"));
    } catch {
      toast.error("Couldn't download the sample file. Try again.");
    }
  };
  const shown = done ?? checked;
  const attention = shown?.lines.filter((line) => line.outcome !== "new" || line.account || line.contact) ?? [];
  return (
    <Card data-tour="event-csv-upload">
      <CardHeader title="Upload a CSV" />
      <CardBody className="flex min-w-0 flex-col gap-3 text-sm">
        <p className="text-fg-muted">
          {`Scanned with another tool? Upload its CSV and each new person becomes a lead of ${eventName}. It is checked first and nothing is saved until you add. People who are already leads are skipped, and an existing account or contact gets a tag named after the event. Nothing is sent.`}
        </p>
        <div>
          <Button size="sm" variant="secondary" onClick={() => void template()}>Download the sample file</Button>
          <p className="mt-1 text-xs text-fg-muted">Columns: first name, last name, email, company, title, phone, notes. Other columns are ignored.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input ref={input} type="file" accept=".csv,.tsv,text/csv" aria-label="CSV file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setChecked(null); setDone(null); }} />
          <Button size="sm" variant="secondary" disabled={!file || send.isPending} onClick={() => file && send.mutate({ f: file, dry: true })}>Check the file</Button>
          {checked && !done && checked.new > 0 && file ? <Button size="sm" disabled={send.isPending} onClick={() => file && send.mutate({ f: file, dry: false })}>{`Add ${checked.new} ${checked.new === 1 ? "lead" : "leads"}`}</Button> : null}
        </div>
        {shown ? (
          <div className="flex min-w-0 flex-col gap-2" role="status" data-testid="csv-upload-result">
            <p className="font-medium">{done ? `Added ${shown.new} ${shown.new === 1 ? "lead" : "leads"}.` : "Checked. Nothing is saved yet."}</p>
            <p className="text-fg-muted">{`${shown.rows} rows: ${shown.new} new, ${shown.repeat_in_file} repeated in the file, ${shown.already_event_lead} already leads, ${shown.invalid} can't be taken.`}</p>
            <p className="text-fg-muted">
              {done
                ? `Tag "${shown.tag}": put on ${shown.tagged_accounts} ${shown.tagged_accounts === 1 ? "account" : "accounts"} and ${shown.tagged_contacts} ${shown.tagged_contacts === 1 ? "contact" : "contacts"}.`
                : `${shown.matches_account} ${shown.matches_account === 1 ? "row matches" : "rows match"} an existing account and ${shown.matches_contact} an existing contact: they get the tag "${shown.tag}".`}
            </p>
            {shown.message ? <p className="text-xs text-fg-muted">{shown.message}</p> : null}
            {attention.length ? (
              <ul className="divide-y divide-line-subtle rounded-md border border-line-subtle" aria-label="Rows to look at">
                {attention.slice(0, 100).map((line) => (
                  <li key={line.row} className="min-w-0 break-words px-3 py-1.5">
                    <span className="font-medium">{`Row ${line.row}: ${WORDS[line.outcome]}`}</span>
                    {` · ${[line.person, line.company, line.email].filter(Boolean).join(" · ")}`}
                    {line.note ? <span className="text-fg-muted">{` · ${line.note}`}</span> : null}
                    {line.account ? <span className="text-fg-muted">{` · account ${line.account}`}</span> : null}
                    {line.contact ? <span className="text-fg-muted">{` · contact ${line.contact}`}</span> : null}
                  </li>
                ))}
              </ul>
            ) : null}
            {shown.lines_shown_of > shown.lines.length ? <p className="text-xs text-fg-muted">{`Showing the first ${shown.lines.length} of ${shown.lines_shown_of} rows.`}</p> : null}
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}
