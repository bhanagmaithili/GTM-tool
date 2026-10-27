import { useMutation } from "@tanstack/react-query";
import { FileSpreadsheet, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { isApiError } from "@/shared/api/http";
import { uploadAccounts, type ImportBatch } from "@/shared/api/legacyAccounts";
import { downloadCsv, toCsv } from "@/shared/lib/csv";
import { Button, Dialog, toast } from "@/shared/ui";
import { TEMPLATE_COLUMNS } from "./importProgress";

interface Props {
  onClose: () => void;
  /** Called with the new import, e.g. to show its progress. */
  onImported: (batch: ImportBatch) => void;
  origin?: "marketing";
}

/** Upload a CSV or XLSX of target companies; progress shows on the Imports panel. */
export function ImportAccountsDialog({ onClose, onImported, origin }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);

  const upload = useMutation({
    mutationFn: (picked: File) => uploadAccounts(picked, origin),
    onSuccess: (batch) => {
      toast.success(`Importing ${batch.total_rows} row${batch.total_rows === 1 ? "" : "s"} from ${batch.filename}`, {
        description: batch.requires_confirmation ? "Some rows aren't Target verdicts: review them before research starts." : "New accounts are researched in the background.",
      });
      onImported(batch);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't import that file"),
  });

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={origin === "marketing" ? "Import Marketing Inbound accounts" : "Import accounts"}
      description="Accounts already in the CRM are skipped. Each new account is researched with Apollo, Hunter and Claude, which uses credits; a file with non-Target verdicts waits for your go-ahead first."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={upload.isPending} disabled={!file} onClick={() => file && upload.mutate(file)}>
            <Upload /> Import
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <input
          ref={input}
          type="file"
          accept=".csv,.xlsx"
          className="sr-only"
          aria-label="Choose a CSV or XLSX file"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
        <button
          type="button"
          onClick={() => input.current?.click()}
          className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-line px-4 py-7 text-center transition-colors hover:bg-surface-raised"
        >
          <FileSpreadsheet aria-hidden className="size-6 text-fg-muted" />
          {file ? (
            <span className="font-medium text-fg">{file.name}</span>
          ) : (
            <>
              <span className="font-medium text-fg">Choose a CSV or XLSX file</span>
              <span className="text-fg-muted">A company name or website column is enough.</span>
            </>
          )}
        </button>
        <p className="text-fg-muted">
          Columns it reads: {TEMPLATE_COLUMNS.join(", ")}. Classification is the TAL verdict: Target, Watch or Non-Target.{" "}
          <button type="button" className="font-medium text-accent hover:underline" onClick={() => downloadCsv("accounts-template.csv", toCsv([TEMPLATE_COLUMNS]))}>
            Download a template
          </button>
        </p>
      </div>
    </Dialog>
  );
}
