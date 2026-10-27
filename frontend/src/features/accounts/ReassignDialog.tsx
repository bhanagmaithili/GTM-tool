import { useMutation } from "@tanstack/react-query";
import { FileSpreadsheet } from "lucide-react";
import { useRef, useState } from "react";

import { isApiError } from "@/shared/api/http";
import { reassignFromFile, type ReassignResult } from "@/shared/api/legacyAccounts";
import { downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Tag, toast, type TagColor } from "@/shared/ui";
import { useRefreshAccounts } from "./useRefreshAccounts";

const STATUS: Record<string, { label: string; color: TagColor }> = {
  ok: { label: "Will change", color: "green" },
  no_change: { label: "Already set", color: "gray" },
  not_found: { label: "Not found", color: "red" },
  ambiguous: { label: "Ambiguous", color: "amber" },
  unknown_rep: { label: "Unknown rep", color: "red" },
  no_identifier: { label: "No account", color: "red" },
};
const TEMPLATE = ["Account", "Domain", "AE email", "SDR email"];

/** New AEs and SDRs for many accounts from a sheet: preview every row, then apply the same file. */
export function ReassignDialog({ onClose }: { onClose: () => void }) {
  const refresh = useRefreshAccounts();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ReassignResult | null>(null);

  const run = useMutation({
    mutationFn: ({ picked, dryRun }: { picked: File; dryRun: boolean }) => reassignFromFile(picked, dryRun),
    onSuccess: (result) => {
      if (result.dry_run) {
        setPreview(result);
        return;
      }
      refresh();
      const applied = result.applied;
      toast.success(applied ? `${formatNumber(applied.ae_changed)} AE and ${formatNumber(applied.sdr_changed)} SDR changes made` : "Owners updated", {
        description: applied?.contacts_touched ? `${formatNumber(applied.contacts_touched)} prospects moved with their accounts; the new owners get one summary email each.` : undefined,
      });
      onClose();
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't read that file"),
  });
  const pick = (picked: File | null) => {
    setFile(picked);
    setPreview(null);
    if (picked) run.mutate({ picked, dryRun: true });
  };
  const changing = preview?.summary.will_change ?? 0;

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Reassign from a file"
      description="One row per account (name or domain) with the new AE and SDR. A blank cell leaves that owner as is; write “unassign” to clear it."
      className="w-[min(44rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!file || !changing} loading={run.isPending && run.variables?.dryRun === false} onClick={() => file && run.mutate({ picked: file, dryRun: false })}>
            Apply {changing ? formatNumber(changing) : ""} change{changing === 1 ? "" : "s"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <input ref={input} type="file" accept=".csv,.xlsx" className="sr-only" aria-label="Choose a CSV or XLSX file" onChange={(event) => pick(event.target.files?.[0] ?? null)} />
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={() => input.current?.click()} loading={run.isPending && run.variables?.dryRun === true}>
            <FileSpreadsheet /> {file ? "Choose another file" : "Choose a CSV or XLSX file"}
          </Button>
          {file ? <span className="truncate text-fg-muted">{file.name}</span> : null}
          <button type="button" className="ml-auto font-medium text-accent hover:underline" onClick={() => downloadCsv("reassign-template.csv", toCsv([TEMPLATE]))}>
            Download a template
          </button>
        </div>
        {preview ? (
          <>
            <p className="text-fg-muted">
              {formatNumber(preview.summary.total ?? preview.rows.length)} rows: {formatNumber(changing)} will change, {formatNumber(preview.summary.no_change ?? 0)} already set,{" "}
              {formatNumber((preview.summary.not_found ?? 0) + (preview.summary.ambiguous ?? 0) + (preview.summary.unknown_rep ?? 0) + (preview.summary.no_identifier ?? 0))} need fixing in the file.
            </p>
            <div className="max-h-80 overflow-auto rounded-lg border border-line">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-surface-raised text-fg-muted">
                  <tr>
                    <th className="px-2.5 py-1.5 font-medium">Row</th>
                    <th className="px-2.5 py-1.5 font-medium">Account</th>
                    <th className="px-2.5 py-1.5 font-medium">AE</th>
                    <th className="px-2.5 py-1.5 font-medium">SDR</th>
                    <th className="px-2.5 py-1.5 font-medium">Result</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-subtle">
                  {preview.rows.map((row) => {
                    const status = STATUS[row.status] ?? { label: row.status, color: "gray" as TagColor };
                    return (
                      <tr key={row.row_number}>
                        <td className="px-2.5 py-1.5 text-fg-subtle tabular-nums">{row.row_number}</td>
                        <td className="px-2.5 py-1.5 text-fg">{row.company_name ?? row.identifier}</td>
                        <td className="px-2.5 py-1.5 text-fg-muted">{row.new_ae && row.new_ae !== row.current_ae ? `${row.current_ae ?? "—"} → ${row.new_ae}` : (row.current_ae ?? "—")}</td>
                        <td className="px-2.5 py-1.5 text-fg-muted">{row.new_sdr && row.new_sdr !== row.current_sdr ? `${row.current_sdr ?? "—"} → ${row.new_sdr}` : (row.current_sdr ?? "—")}</td>
                        <td className="px-2.5 py-1.5">
                          <Tag color={status.color}>{status.label}</Tag>
                          {row.message && row.status !== "ok" ? <span className="mt-0.5 block text-fg-subtle">{row.message}</span> : null}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
