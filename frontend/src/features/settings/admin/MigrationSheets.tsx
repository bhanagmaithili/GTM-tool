import { useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, Upload } from "lucide-react";
import { useState, type ChangeEvent } from "react";

import { getGetMigrationQueryKey, discardUnmatchedRow, importRepSheet, mapUnmatchedRow, previewRepSheet, retryUnmatchedRow, saySheetsAreIn } from "@/shared/api/generated/migration/migration";
import type { MigrationOverview, SheetPreview, SheetResult, UnmatchedView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { AccountSearch } from "@/features/prospects/AccountSearch";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, Field, Select, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const FIELD_LABELS: Record<string, string> = {
  first_name: "First name", last_name: "Last name", full_name: "Full name", title: "Title", company: "Company", domain: "Domain or website", linkedin_company_url: "Company LinkedIn",
  email: "Email", phone: "Phone", mobile: "Mobile", linkedin_url: "LinkedIn", location: "Location", status: "Status", notes: "Notes", last_contacted: "Last contacted",
}; // prettier-ignore

type Mappings = Record<string, Record<string, string | null>>;

// The generated client appends this to a FormData, and only its type says string.
const asUpload = (file: File) => file as unknown as string;

function ImportDialog({ view, onClose, onDone }: { view: MigrationOverview; onClose: () => void; onDone: () => void }) {
  const [rep, setRep] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<SheetPreview | null>(null);
  const [mappings, setMappings] = useState<Mappings>({});
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SheetResult | null>(null);

  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    const chosen = event.target.files?.[0];
    if (!chosen) return;
    setBusy(true);
    try {
      const read = await previewRepSheet({ file: asUpload(chosen) });
      setFile(chosen);
      setPreview(read);
      setMappings(Object.fromEntries(read.tabs.map((tab) => [tab.name, Object.fromEntries(tab.columns.map((column) => [column.header, column.field]))])));
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That file didn't open");
    } finally {
      setBusy(false);
    }
  };
  const run = async () => {
    if (!file) return;
    setBusy(true);
    try {
      setResult(await importRepSheet({ file: asUpload(file), rep_id: rep, mappings: JSON.stringify(mappings) }));
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The import didn't finish");
    } finally {
      setBusy(false);
    }
  };
  const toggle = (name: string, on: boolean, columns: SheetPreview["tabs"][number]["columns"]) =>
    setMappings((current) => {
      const next = { ...current };
      if (on) next[name] = Object.fromEntries(columns.map((column) => [column.header, column.field]));
      else delete next[name];
      return next;
    });
  const setField = (tab: string, header: string, field: string) => setMappings((current) => ({ ...current, [tab]: { ...current[tab], [header]: field || null } }));

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Import rep sheet"
      footer={
        result ? (
          <Button onClick={onClose}>Close</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy || !rep || !preview || !Object.keys(mappings).length} onClick={() => void run()}>
              {busy ? "Working…" : "Import"}
            </Button>
          </>
        )
      }
    >
      {result ? (
        <p className="text-sm text-fg">
          {result.rows} rows: {result.created} new, {result.matched} already here ({result.filled} filled in), {result.unmatched} waiting for a company. Notes added: {result.notes}. Values kept beside what was there: {result.conflicts}.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          <Field label="Whose sheet">
            <Select value={rep} onChange={(event) => setRep(event.target.value)}>
              <option value="">Choose a rep</option>
              {view.reps.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Excel or CSV file">
            <input type="file" accept=".xlsx,.xlsm,.csv,.tsv" className="block w-full text-sm text-fg" onChange={(event) => void pick(event)} />
          </Field>
          <p className="text-xs text-fg-muted">The file is read and not kept.</p>
          {preview?.tabs.map((tab) => (
            <section key={tab.name} className="rounded-lg border border-line">
              <label className="flex items-center gap-2 border-b border-line-subtle px-3 py-2 text-sm font-medium text-fg">
                <input type="checkbox" checked={Boolean(mappings[tab.name])} onChange={(event) => toggle(tab.name, event.target.checked, tab.columns)} />
                {tab.name} <span className="font-normal text-fg-muted">{tab.rows} rows</span>
              </label>
              {mappings[tab.name] ? (
                <ul className="max-h-64 divide-y divide-line-subtle overflow-y-auto">
                  {tab.columns.map((column) => (
                    <li key={column.header} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 text-xs">
                      <span className="min-w-0 flex-1 basis-40">
                        <span className="block truncate font-medium text-fg">{column.header}</span>
                        {column.example ? <span className="block truncate text-fg-muted">{column.example}</span> : null}
                      </span>
                      <Select aria-label={`What ${column.header} holds`} className="w-40" value={mappings[tab.name][column.header] ?? ""} onChange={(event) => setField(tab.name, column.header, event.target.value)}>
                        <option value="">Keep as extra</option>
                        {preview.fields.map((field) => (
                          <option key={field} value={field}>
                            {FIELD_LABELS[field] ?? field}
                          </option>
                        ))}
                      </Select>
                    </li>
                  ))}
                </ul>
              ) : null}
            </section>
          ))}
        </div>
      )}
    </Dialog>
  );
}

function RowActions({ row, busy, onAct, onMap }: { row: UnmatchedView; busy: boolean; onAct: (work: () => Promise<MigrationOverview>) => void; onMap: () => void }) {
  return (
    <span className="flex gap-1">
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAct(() => retryUnmatchedRow(row.id))}>
        Retry
      </Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={onMap}>
        Choose company
      </Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAct(() => discardUnmatchedRow(row.id))}>
        Discard
      </Button>
    </span>
  );
}

/** Rep sheets (spec 31.4): who has sent theirs, the upload, and the rows whose company isn't in the CRM. */
export function MigrationSheets({ view, confirmed }: { view: MigrationOverview; confirmed: boolean }) {
  const queryClient = useQueryClient();
  const [importing, setImporting] = useState(false);
  const [mapping, setMapping] = useState<UnmatchedView | null>(null);
  const [busy, setBusy] = useState(false);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: getGetMigrationQueryKey() });
  const act = async (work: () => Promise<MigrationOverview>) => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetMigrationQueryKey(), await work());
      setMapping(null);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const sent = view.reps.filter((rep) => rep.sheets > 0).length;
  return (
    <>
      <SettingsCard
        title="Rep sheets"
        icon={<FileSpreadsheet aria-hidden className="size-4 text-fg-muted" />}
        description={`${sent} of ${view.reps.length} reps have sent a sheet. An account waits for its rep's sheet until Sunday noon.`}
        actions={
          <span className="flex flex-wrap gap-2">
            {confirmed && !view.first_pass_over ? (
              <Button size="sm" disabled={busy} onClick={() => void act(() => saySheetsAreIn())}>
                Sheets are in
              </Button>
            ) : null}
            <Button size="sm" variant="primary" disabled={!confirmed} onClick={() => setImporting(true)}>
              <Upload aria-hidden className="size-3.5" /> Import rep sheet
            </Button>
          </span>
        }
      >
        {view.reps.length ? (
          <ul className="divide-y divide-line-subtle">
            {view.reps.map((rep) => (
              <li key={rep.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <span className="text-fg">{rep.name}</span>
                <span className="text-xs text-fg-muted">{rep.last_at ? `${rep.sheets} ${rep.sheets === 1 ? "sheet" : "sheets"}, last ${formatDateTime(rep.last_at)}` : "No sheet yet"}</span>
              </li>
            ))}
          </ul>
        ) : null}
      </SettingsCard>
      <SettingsCard title="Rows waiting for a company" icon={<FileSpreadsheet aria-hidden className="size-4 text-fg-muted" />} description={`${view.unmatched_total} from sheets and Instantly. No company is created for these: choose one or discard them.`}>
        {view.unmatched.length ? (
          <ul className="divide-y divide-line-subtle">
            {view.unmatched.map((row) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1 basis-56">
                  <span className="block break-words text-fg">{row.who}{row.company ? ` at ${row.company}` : ""}</span>
                  <span className="block break-words text-xs text-fg-muted">
                    {row.rep_name ? `${row.rep_name}, ` : ""}{row.file_name}{row.tab ? ` / ${row.tab}` : ""}{row.row_number ? ` row ${row.row_number}` : ""}. {row.reason}
                  </span>
                </span>
                <RowActions row={row} busy={busy} onAct={(work) => void act(work)} onMap={() => setMapping(row)} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-4 py-3 text-sm text-fg-muted">Nothing's waiting.</p>
        )}
      </SettingsCard>
      {importing ? <ImportDialog view={view} onClose={() => setImporting(false)} onDone={refresh} /> : null}
      <Dialog open={mapping !== null} onOpenChange={(open) => !open && setMapping(null)} title={`Which company is ${mapping?.who ?? "this"} at?`} footer={<Button onClick={() => setMapping(null)}>Cancel</Button>}>
        <AccountSearch onPick={(account) => mapping && void act(() => mapUnmatchedRow(mapping.id, { company_id: account.id }))} />
      </Dialog>
    </>
  );
}
