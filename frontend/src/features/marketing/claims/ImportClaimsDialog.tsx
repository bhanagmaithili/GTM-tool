import { Upload } from "lucide-react";
import { useRef, useState } from "react";

import { Button, Dialog, Tag, toast } from "@/shared/ui";
import { type ImportAction, type ImportResult, useApplyClaimsImport, useCheckClaimsImport } from "./importApi";

const WHAT: Record<ImportAction, { label: string; color: "green" | "gray" | "red" }> = {
  create: { label: "Will add", color: "green" },
  skip_exists: { label: "Already there", color: "gray" },
  skip_duplicate: { label: "Repeated in file", color: "gray" },
  invalid: { label: "Can't use", color: "red" },
};

/** Add a list of competitor claims from a CSV: check the file first, see what would be added or left alone, then add them as drafts for the product reviewer or an admin to approve. A claim that already exists is never changed. Nothing is sent. */
export function ImportClaimsDialog({ onClose }: { onClose: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const check = useCheckClaimsImport();
  const apply = useApplyClaimsImport();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const busy = check.isPending || apply.isPending;

  const pick = (chosen: File | undefined) => {
    if (!chosen) return;
    setFile(chosen);
    setResult(null);
    setProblem(null);
    check.mutate(chosen, { onSuccess: setResult, onError: (error) => setProblem(error instanceof Error ? error.message : "That file couldn't be checked") });
    if (input.current) input.current.value = "";
  };
  const add = () => {
    if (!file || !result) return;
    apply.mutate(
      { file, sha: result.file_sha },
      {
        onSuccess: (done) => {
          toast.success(`${done.create} claim${done.create === 1 ? "" : "s"} added as drafts`);
          setResult(done);
        },
        onError: (error) => setProblem(error instanceof Error ? error.message : "The claims weren't added"),
      },
    );
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title="Import claims from a CSV"
      description="Columns: ID, competitor, claim, source URL, date seen, expires (all but competitor and claim are optional; dates as 2026-11-17). The file is checked first. Claims are added as drafts; ones that already exist are never changed."
      footer={
        <>
          {problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>{result?.applied ? "Done" : "Cancel"}</Button>
          {result && !result.applied ? (
            <Button variant="primary" loading={apply.isPending} disabled={result.create === 0} onClick={add}>
              Add {result.create} claim{result.create === 1 ? "" : "s"}
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex min-w-0 flex-col gap-3">
        <input ref={input} type="file" accept=".csv,text/csv" hidden aria-label="Claims CSV file" onChange={(event) => pick(event.target.files?.[0])} />
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => input.current?.click()} disabled={busy || result?.applied}>
            <Upload /> {check.isPending ? "Checking" : file ? "Choose another file" : "Choose a CSV"}
          </Button>
          {file ? <span className="min-w-0 truncate text-sm text-fg-muted">{file.name}</span> : null}
        </div>
        {result ? (
          <>
            <p className="text-sm" role="status">
              {result.applied ? "Added" : "Checked"}: {result.create} {result.applied ? "added" : "to add"} · {result.skip_exists + result.skip_duplicate} left alone · {result.invalid} can't be used
              {result.applied ? "" : ". Nothing is saved until you press Add."}
            </p>
            <ul className="flex max-h-80 flex-col divide-y divide-line-subtle overflow-auto rounded-lg border border-line-subtle">
              {result.rows.map((row) => (
                <li key={row.line} className="flex min-w-0 flex-col gap-1 px-3 py-2 text-sm">
                  <span className="flex flex-wrap items-center gap-2">
                    <Tag color={WHAT[row.action].color}>{WHAT[row.action].label}</Tag>
                    <span className="text-fg-muted">Line {row.line}</span>
                    <span className="font-medium">{row.competitor || "No competitor"}</span>
                    {row.external_id ? <span className="text-fg-muted">{row.external_id}</span> : null}
                  </span>
                  <span className="break-words">{row.claim || "No claim wording"}</span>
                  {row.reason ? <span className="text-fg-muted">{row.reason}</span> : null}
                  {row.warning ? <span className="text-warning">{row.warning}</span> : null}
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
