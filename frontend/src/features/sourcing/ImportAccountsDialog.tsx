import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { Badge, Button, Dialog, Field, Spinner, Textarea, toast } from "@/shared/ui";
import { importSourcingAccounts, previewAccountImport, type ImportOutcome, type SourcingImportPreview } from "./importApi";

const OUTCOME: Record<ImportOutcome, { label: string; tone: "success" | "warning" | "neutral" | "danger" | "info" }> = {
  new: { label: "New", tone: "success" },
  near_duplicate: { label: "Near duplicate", tone: "warning" },
  returning: { label: "Returning", tone: "info" },
  existing: { label: "Existing account", tone: "neutral" },
  already_queued: { label: "Already in queue", tone: "neutral" },
  invalid_domain: { label: "Invalid domain", tone: "danger" },
  free_mail: { label: "Free mail", tone: "danger" },
  duplicate_in_list: { label: "Repeated in list", tone: "neutral" },
  empty: { label: "Empty", tone: "neutral" },
};
const SHOWN = 200; // the table shows this many lines; the counts and the import cover every row

/**
 * Import a company list (name and domain) into Account Research. The preview saves nothing. The import puts the new and near-duplicate rows in the review queue marked
 * Imported; approving one there makes the account and starts the normal flow. There is no limit on the number of rows. The section is the tab it is opened from.
 */
export function ImportAccountsDialog({ section, open, onClose, onImported }: { section: "sales" | "partner"; open: boolean; onClose: () => void; onImported: () => void }) {
  const [text, setText] = useState("");
  const [filename, setFilename] = useState<string | undefined>();
  const [preview, setPreview] = useState<SourcingImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const body = () => ({ section, text, filename, expected: preview?.will_import });
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const reset = () => {
    setText("");
    setFilename(undefined);
    setPreview(null);
    onClose();
  };
  const readFile = async (file: File | undefined) => {
    if (!file) return;
    setFilename(file.name);
    setText(await file.text());
    setPreview(null);
  };
  const owners = Boolean(preview?.lines.some((line) => line.ae || line.sdr || /^Imported without /.test(line.note ?? "")));
  const counts: [string, number][] = preview
    ? [["New", preview.new], ["Near duplicates (flagged)", preview.near_duplicates], ["Returning", preview.returning], ["Existing accounts (skipped)", preview.existing], ["Already in this queue (skipped)", preview.already_queued], ["Invalid or free-mail domain", preview.invalid + preview.free_mail], ["Repeated in the list", preview.duplicates_in_list], ["Empty rows", preview.empty]]
    : [];
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && reset()}
      title="Import accounts"
      description="A company name and its domain per line, and optionally its AE and SDR. They go to the review queue marked Imported; nothing becomes an account until someone approves it there, and then it goes to the AE and SDR you named."
      footer={
        <>
          <Button variant="ghost" onClick={reset}>
            Cancel
          </Button>
          <Button variant={preview ? "ghost" : "primary"} disabled={busy || !text.trim()} onClick={() => run(async () => setPreview(await previewAccountImport({ section, text, filename })))}>
            {busy && !preview ? "Checking…" : preview ? "Check again" : "Preview"}
          </Button>
          {preview ? (
            <Button
              variant="primary"
              disabled={busy || preview.will_import === 0}
              onClick={() =>
                run(async () => {
                  const done = await importSourcingAccounts(body());
                  toast.success(`${done.imported} accounts added to ${done.queue}, ${done.skipped} skipped`);
                  onImported();
                  reset();
                })
              }
            >
              {busy ? "Importing…" : `Import ${preview.will_import}`}
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex h-8 cursor-pointer items-center rounded-md border border-line bg-surface px-3 text-sm font-medium text-fg shadow-card hover:bg-surface-hover focus-within:ring-3 focus-within:ring-ring-soft">
            <input type="file" accept=".csv,.tsv,.txt" aria-label="Choose a file" onChange={(event) => void readFile(event.target.files?.[0])} className="sr-only" />
            Choose a file
          </label>
          <span className="min-w-0 text-sm break-words text-fg-muted">{filename ?? "No file chosen"}</span>
        </div>
        <Field label="Or paste the list" hint="First row: Company, Domain, and optionally AE and SDR (work emails or full names). Any number of rows.">
          <Textarea rows={6} value={text} placeholder={"Company,Domain,AE,SDR\nAcme,acme.com,ae@beacon.li,sdr@beacon.li"} onChange={(event) => { setText(event.target.value); setPreview(null); }} />
        </Field>
        {busy && !preview ? <Spinner /> : null}
        {preview ? (
          <div className="flex flex-col gap-2" data-tour="account-import-result">
            <p className="text-sm text-fg">{preview.rows} rows: {preview.will_import} will go to {preview.queue}{preview.with_owners ? `, ${preview.with_owners} with an AE or SDR from the file` : ""}.</p>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm sm:grid-cols-4">
              {counts.map(([label, value]) => (
                <div key={label} className="flex min-w-0 flex-col rounded-md bg-surface-overlay px-2 py-1">
                  <dt className="text-xs break-words text-fg-muted">{label}</dt>
                  <dd className="font-medium text-fg tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>
            <div className="max-h-72 overflow-auto rounded-md border border-line">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 bg-surface-overlay text-xs text-fg-muted">
                  <tr><th className="px-2 py-1">Row</th><th className="px-2 py-1">Company</th><th className="px-2 py-1">Domain</th>{owners ? <th className="px-2 py-1">AE / SDR</th> : null}<th className="px-2 py-1">Result</th></tr>
                </thead>
                <tbody>
                  {preview.lines.slice(0, SHOWN).map((line) => (
                    <tr key={line.row} className="border-t border-line-subtle align-top">
                      <td className="px-2 py-1 tabular-nums text-fg-muted">{line.row}</td>
                      <td className="px-2 py-1 break-words">{line.company || "—"}</td>
                      <td className="px-2 py-1 break-all">{line.domain || "—"}</td>
                      {owners ? <td className="px-2 py-1 break-words">{line.ae || line.sdr ? [line.ae && `AE ${line.ae}`, line.sdr && `SDR ${line.sdr}`].filter(Boolean).join(" · ") : "—"}</td> : null}
                      <td className="px-2 py-1"><Badge tone={OUTCOME[line.outcome].tone}>{OUTCOME[line.outcome].label}</Badge>{line.note ? <span className="mt-0.5 block text-xs text-fg-muted">{line.note}</span> : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {preview.lines.length > SHOWN ? <p className="text-xs text-fg-muted">Showing the first {SHOWN} of {preview.lines.length} rows. The counts and the import cover all of them.</p> : null}
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
