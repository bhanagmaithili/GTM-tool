import { FolderOpen } from "lucide-react";
import { useState } from "react";

import { importExistingDataFolder, readExistingDataFolder } from "@/shared/api/generated/migration/migration";
import type { ExistingImportFiles, JobView, MigrationOverview } from "@/shared/api/generated/model";
import { Button, Field, Input, Select } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { FIELD_LABELS } from "./migrationFields";

interface Column {
  header: string;
  field: string | null;
  example: string | null;
}
interface PreviewTab {
  name: string;
  rows: number;
  columns: Column[];
  role: string;
  read_me?: boolean;
  notes?: string[];
}
interface PreviewFile {
  id: string;
  name: string;
  rep_id: string | null;
  tabs: PreviewTab[];
  error: string | null;
  already_imported?: boolean;
}
type Choices = ExistingImportFiles;

const ROLES: [string, string][] = [["import", "Import"], ["fill", "Import, then find what's missing"], ["tracking", "Tracking only"], ["accounts", "Accounts only, no contacts"], ["skip", "Skip"]];

const count = (value: unknown, word: string) => `${Number(value ?? 0)} ${word}${Number(value ?? 0) === 1 ? "" : "s"}`;

const mappingOf = (tab: PreviewTab) => Object.fromEntries(tab.columns.map((column) => [column.header, column.field]));

const startingChoices = (files: PreviewFile[]): Choices =>
  Object.fromEntries(
    files
      .filter((file) => file.tabs.length)
      .map((file) => {
        // A Read me tab is for reading, so it starts unticked with its words on show, as does anything with no contacts or companies to take.
        const tabs = file.tabs.filter((tab) => !tab.read_me && tab.role !== "skip");
        return [file.id, { rep_id: file.rep_id, tabs: Object.fromEntries(tabs.map((tab) => [tab.name, mappingOf(tab)])), roles: Object.fromEntries(tabs.map((tab) => [tab.name, tab.role])) }];
      }),
  );

function FileRow({ file, view, choice, onChange }: { file: PreviewFile; view: MigrationOverview; choice: Choices[string] | undefined; onChange: (next: Choices[string]) => void }) {
  const tabs = choice?.tabs ?? {};
  const roles = choice?.roles ?? {};
  const setTab = (tab: PreviewTab, on: boolean) => {
    const next = { ...tabs };
    if (on) next[tab.name] = mappingOf(tab);
    else delete next[tab.name];
    // Ticking something that starts as skip means it should go in.
    onChange({ rep_id: choice?.rep_id ?? null, tabs: next, roles: { ...roles, [tab.name]: on && (roles[tab.name] ?? tab.role) === "skip" ? "import" : (roles[tab.name] ?? tab.role) } });
  };
  const setField = (tab: string, header: string, field: string) => onChange({ rep_id: choice?.rep_id ?? null, roles, tabs: { ...tabs, [tab]: { ...tabs[tab], [header]: field || null } } });
  const fields = view.existing_fields;
  return (
    <li className="flex flex-col gap-2 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="min-w-0 flex-1 basis-56 break-words font-medium text-fg">{file.name}</span>
        {file.tabs.length ? (
          <Select aria-label={`What ${file.name} is`} className="w-44" value={choice?.rep_id ?? ""} onChange={(event) => onChange({ rep_id: event.target.value || null, tabs, roles })}>
            <option value="">Existing data</option>
            {view.reps.map((rep) => (
              <option key={rep.id} value={rep.id}>
                {rep.name}'s sheet
              </option>
            ))}
          </Select>
        ) : null}
      </div>
      {file.error ? <p className="break-words text-xs text-fg-muted">{file.error}</p> : null}
      {file.already_imported ? <p className="text-xs text-fg-muted">Already imported, so it's skipped.</p> : null}
      {file.tabs.map((tab) => (
        <section key={tab.name} className="rounded-lg border border-line">
          <label className="flex items-center gap-2 border-b border-line-subtle px-3 py-2 font-medium text-fg">
            <input type="checkbox" checked={Boolean(tabs[tab.name])} onChange={(event) => setTab(tab, event.target.checked)} />
            <span className="min-w-0 break-words">{tab.name}</span> <span className="font-normal text-fg-muted">{tab.rows === 1 ? "1 row" : `${tab.rows} rows`}</span>
          </label>
          {tab.notes?.length ? (
            <ul aria-label={`Notes in ${tab.name}`} className="flex flex-col gap-1 border-b border-line-subtle px-3 py-2 text-xs text-fg-muted">
              {tab.notes.map((note) => (
                <li key={note} className="break-words">
                  {note}
                </li>
              ))}
            </ul>
          ) : null}
          {tabs[tab.name] ? (
            <div className="border-b border-line-subtle px-3 py-2">
              <Select aria-label={`What to do with ${tab.name}`} className="w-full max-w-xs" value={roles[tab.name] ?? tab.role} onChange={(event) => onChange({ rep_id: choice?.rep_id ?? null, tabs, roles: { ...roles, [tab.name]: event.target.value } })}>
                {ROLES.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </Select>
            </div>
          ) : null}
          {tabs[tab.name] ? (
            <ul className="max-h-64 divide-y divide-line-subtle overflow-y-auto">
              {tab.columns.map((column) => (
                <li key={column.header} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 text-xs">
                  <span className="min-w-0 flex-1 basis-40">
                    <span className="block truncate font-medium text-fg">{column.header}</span>
                    {column.example ? <span className="block truncate text-fg-muted">{column.example}</span> : null}
                  </span>
                  <Select aria-label={`What ${column.header} holds in ${tab.name}`} className="w-40" value={tabs[tab.name][column.header] ?? ""} onChange={(event) => setField(tab.name, column.header, event.target.value)}>
                    <option value="">Keep as extra</option>
                    {fields.map((field) => (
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
    </li>
  );
}

function Checking({ job, view, busy, onAct }: { job: JobView; view: MigrationOverview; busy: boolean; onAct: (work: () => Promise<MigrationOverview>, done?: string) => void }) {
  const files = (job.report.files ?? []) as PreviewFile[];
  const [choices, setChoices] = useState<Choices>(() => startingChoices(files));
  const ticked = Object.fromEntries(Object.entries(choices).filter(([, choice]) => Object.keys(choice.tabs ?? {}).length));
  return (
    <>
      <p className="px-4 pt-3 text-sm text-fg">
        {count(job.report.file_count, "file")}, {count(job.report.tab_count, "tab")}, {count(job.report.row_count, "row")}. Untick anything that shouldn't go in. A file marked as a rep's sheet goes in as that rep's.
      </p>
      <ul className="divide-y divide-line-subtle">
        {files.map((file) => (
          <FileRow key={file.id} file={file} view={view} choice={choices[file.id]} onChange={(next) => setChoices((current) => ({ ...current, [file.id]: next }))} />
        ))}
      </ul>
      <span className="flex justify-end px-4 pb-3">
        <Button variant="primary" disabled={busy || !Object.keys(ticked).length} onClick={() => onAct(() => importExistingDataFolder({ files: ticked, listing: job.report.listing as string | undefined }), "Importing on the next run")}>
          Import what's ticked
        </Button>
      </span>
    </>
  );
}

/** M2b (spec 31.16): the folder of what Beacon already has, read from Drive. Prospecting waits for this. */
export function MigrationExisting({ view, confirmed, busy, onAct }: { view: MigrationOverview; confirmed: boolean; busy: boolean; onAct: (work: () => Promise<MigrationOverview>, done?: string) => void }) {
  const job = view.jobs.find((item) => item.key === "M2b");
  const [link, setLink] = useState(view.existing_folder_link ?? "");
  if (!job) return null;
  const reading = job.status === "running" && job.phase !== "import";
  const importing = job.status === "running" && !reading;
  const files = (job.report.files ?? []) as PreviewFile[];
  return (
    <SettingsCard tour="migration-existing" title="Import existing data folder" icon={<FolderOpen aria-hidden className="size-4 text-fg-muted" />} description="Active deals, prospects, contacts and enrichment. Blanks are filled and nothing's overwritten. Prospecting and Release held accounts stay locked until this is done.">
      <div className="flex flex-wrap items-end gap-2 px-4 py-3">
        <Field label="Google Drive folder" className="min-w-0 flex-1 basis-64">
          <Input value={link} placeholder="https://drive.google.com/drive/folders/..." disabled={!confirmed} onChange={(event) => setLink(event.target.value)} />
        </Field>
        <Button disabled={busy || !confirmed || !link.trim() || importing} onClick={() => onAct(() => readExistingDataFolder({ link: link.trim() }), "Reading it on the next run")}>
          Read folder
        </Button>
      </div>
      {reading ? <p className="px-4 pb-3 text-sm text-fg-muted">Reading the folder. This takes a couple of minutes, using your Google account.</p> : null}
      {importing ? <p className="px-4 pb-3 text-sm text-fg-muted">Importing. Dedupe, history and eligibility run again once it's in.</p> : null}
      {job.status === "dry_run_done" && files.length ? <Checking key={String(job.report.listing ?? files.map((file) => file.id).join())} job={job} view={view} busy={busy} onAct={onAct} /> : null}
      {job.status === "done" ? (
        <p className="px-4 pb-3 text-sm text-fg-muted">{job.report.nothing_new ? "Nothing new in that folder: every sheet is already imported." : "Imported. When more files are added, read the folder again. Only new or changed files go in, and M3 to M5 run again."}</p>
      ) : null}
    </SettingsCard>
  );
}
