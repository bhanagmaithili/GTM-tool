import { useState } from "react";

import { uploadLinkedinFormCsv } from "@/shared/api/generated/intake/intake";
import type { LinkedinCsvResult } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";

const asUpload = (file: File) => file as unknown as string;

/** A LinkedIn lead form's CSV from Campaign Manager: name the form, check it with a dry run, then add its leads to the inbox. */
export function LinkedinFormUploadDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState("");
  const [checked, setChecked] = useState<LinkedinCsvResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const result = await uploadLinkedinFormCsv({ file: asUpload(file) }, { form: form.trim(), dry_run: dryRun });
      if (dryRun) return setChecked(result);
      toast.success(`${result.added} added to the inbox`, {
        description: [result.duplicates && `${result.duplicates} already there`, result.bad && `${result.bad} skipped`].filter(Boolean).join(", ") || undefined,
      });
      onDone();
    } catch (problem) {
      setError(isApiError(problem) ? problem.message : "The upload didn't go through. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const ready = Boolean(file) && form.trim().length > 0;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Upload a LinkedIn lead form"
      description="The CSV downloaded from LinkedIn Campaign Manager for one form. Check it first: nothing is added until you confirm, and nothing is sent."
      className="w-[min(36rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button disabled={busy || !ready} onClick={() => void send(true)}>
            {busy && !checked ? "Checking…" : "Check the file"}
          </Button>
          <Button variant="primary" disabled={busy || !ready || !checked || checked.added === 0} onClick={() => void send(false)}>
            {busy && checked ? "Adding…" : checked ? `Add ${checked.added} leads` : "Add leads"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {error ? <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p> : null}
        <Field label="Form name" hint="As it is in Campaign Manager, e.g. BigBookLGF. It is the lead's campaign, and the same file uploaded twice adds nothing.">
          <Input value={form} onChange={(event) => (setForm(event.target.value), setChecked(null))} placeholder="BigBookLGF" />
        </Field>
        <Field label="The CSV" hint="Any columns: email, name, company, job title, phone and country are found by their names; the form's own questions are kept with each lead.">
          <Input type="file" accept=".csv,.tsv,.txt,text/csv" onChange={(event) => (setFile(event.target.files?.[0] ?? null), setChecked(null))} />
        </Field>
        {checked ? (
          <div className="flex flex-col gap-2 rounded-md border border-line-subtle px-3 py-2 text-sm" data-testid="linkedin-check">
            <p className="font-medium text-fg">
              {checked.rows} rows: {checked.added} would be added, {checked.duplicates} already there, {checked.bad} can't be taken.
            </p>
            <p className="text-xs text-fg-muted">
              Read from: {Object.entries(checked.matched ?? {}).map(([field, column]) => `${field.replace("_", " ")} = ${column}`).join(", ") || "no known columns"}.
            </p>
            {checked.kept_as_answers?.length ? <p className="text-xs text-fg-muted">Kept as the form's answers: {checked.kept_as_answers.join(", ")}.</p> : null}
            {checked.notes?.length ? (
              <ul className="list-disc pl-4 text-xs text-danger">
                {checked.notes.map((note) => (
                  <li key={note.row}>
                    Row {note.row}: {note.reason}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
