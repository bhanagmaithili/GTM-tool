import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Download, Upload } from "lucide-react";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { cancelImport, confirmImport, exportImportCsv, exportProspectsCsv, listImports, type ImportBatch } from "@/shared/api/legacyAccounts";
import { downloadBlob } from "@/shared/lib/csv";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Button, Dialog, EmptyState, ErrorState, Skeleton, Tag, toast } from "@/shared/ui";
import { useRefreshAccounts } from "../useRefreshAccounts";
import { etaText, fileSlug, importErrors, importPercent, importState } from "./importProgress";

const STATE_TAG = {
  review: { color: "amber", label: "Waiting for review" },
  running: { color: "blue", label: "Researching" },
  done: { color: "green", label: "Done" },
  failed: { color: "red", label: "Failed" },
  kept: { color: "gray", label: "Kept without research" },
} as const;

interface Props {
  onClose: () => void;
  onImport?: () => void;
  /** Show one import's accounts on the list. */
  onView: (batchId: string) => void;
  isAdmin: boolean;
  origin?: "marketing";
}

/** Recent imports with their progress; refreshes itself while one is still running. */
export function ImportsSheet({ onClose, onImport, onView, isAdmin, origin }: Props) {
  const queryKey = ["account-imports", origin ?? "sales"];
  const imports = useQuery({
    queryKey,
    queryFn: () => listImports(origin),
    refetchInterval: (query) => ((query.state.data ?? []).some((batch) => importState(batch) === "running") ? 4000 : false),
  });

  return (
    <Dialog
      side="right"
      open
      onOpenChange={(open) => !open && onClose()}
      title="Imports"
      description="Each file's accounts, their research progress and what was skipped."
      footer={
        onImport ? (
          <Button variant="primary" onClick={onImport}>
            <Upload /> Import a file
          </Button>
        ) : undefined
      }
    >
      {imports.isLoading ? (
        <div className="flex flex-col gap-3">
          {Array.from({ length: 3 }, (_, index) => (
            <Skeleton key={index} className="h-32" />
          ))}
        </div>
      ) : imports.error ? (
        <ErrorState title="Imports didn't load" action={<Button onClick={() => void imports.refetch()}>Retry</Button>} />
      ) : !imports.data?.length ? (
        <EmptyState title="No imports yet" description="Import a CSV or XLSX of target companies to add them in bulk." />
      ) : (
        <ul className="flex flex-col gap-3">
          {imports.data.map((batch) => (
            <ImportCard key={batch.id} batch={batch} queryKey={queryKey} isAdmin={isAdmin} onView={() => onView(batch.id)} />
          ))}
        </ul>
      )}
    </Dialog>
  );
}

function ImportCard({ batch, queryKey, isAdmin, onView }: { batch: ImportBatch; queryKey: string[]; isAdmin: boolean; onView: () => void }) {
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const [showErrors, setShowErrors] = useState(false);
  const state = importState(batch);
  const tag = STATE_TAG[state];
  const errors = importErrors(batch.error_log);
  const verdicts = batch.verdict_summary;
  const eta = etaText(batch.eta_seconds);

  const decide = useMutation({
    mutationFn: (research: boolean) => (research ? confirmImport(batch.id) : cancelImport(batch.id)),
    onSuccess: (_, research) => {
      void queryClient.invalidateQueries({ queryKey });
      refresh();
      toast.success(research ? "Research started for the whole file" : "Accounts kept without research");
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't update the import"),
  });
  const download = useMutation({
    mutationFn: async (what: "accounts" | "prospects") => {
      const blob = what === "accounts" ? await exportImportCsv(batch.id) : await exportProspectsCsv(batch.id);
      downloadBlob(`${fileSlug(batch.filename)}-${what}.csv`, blob);
    },
    onError: () => toast.error("Couldn't download that file"),
  });

  return (
    <li className="flex flex-col gap-3 rounded-lg border border-line p-3.5 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-medium text-fg">{batch.filename}</p>
          <p className="text-xs text-fg-muted">
            {batch.created_by_name ?? "Beacon"} · {formatRelative(batch.created_at)}
          </p>
        </div>
        <Tag color={tag.color} dot>
          {tag.label}
        </Tag>
      </div>

      {state === "running" ? (
        <div className="flex flex-col gap-1">
          <svg role="progressbar" aria-label="Import progress" aria-valuenow={importPercent(batch)} aria-valuemin={0} aria-valuemax={100} viewBox="0 0 100 6" preserveAspectRatio="none" className="h-1.5 w-full">
            <rect width="100" height="6" rx="3" className="fill-surface-overlay" />
            <rect width={Math.max(importPercent(batch), 2)} height="6" rx="3" className="fill-accent" />
          </svg>
          <p className="text-xs text-fg-muted">
            {batch.progress_message ?? `${batch.processed_rows} of ${batch.total_rows} rows`}
            {eta ? ` · ${eta}` : ""}
          </p>
        </div>
      ) : null}

      <dl className="grid grid-cols-3 gap-2 text-xs">
        {[
          ["Accounts", batch.created_companies],
          ["Prospects found", batch.contacts_found ?? 0],
          ["Skipped", batch.skipped_rows],
        ].map(([label, value]) => (
          <div key={label} className="rounded-md bg-surface-raised px-2.5 py-1.5">
            <dt className="text-fg-muted">{label}</dt>
            <dd className="font-medium text-fg tabular-nums">{formatNumber(Number(value))}</dd>
          </div>
        ))}
      </dl>

      {state === "review" ? (
        <div className="flex flex-col gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2.5">
          <p className="flex items-start gap-2 text-fg">
            <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
            <span>
              {verdicts?.target ?? 0} Target, {verdicts?.watch ?? 0} Watch, {verdicts?.non_target ?? 0} Non-Target and {verdicts?.unknown ?? 0} without a verdict. Researching all of them spends Apollo,
              Hunter and Claude credits on accounts you may not want.
            </span>
          </p>
          {isAdmin ? (
            <div className="flex flex-wrap justify-end gap-2">
              <Button size="sm" loading={decide.isPending && decide.variables === false} onClick={() => decide.mutate(false)}>
                Keep without research
              </Button>
              <Button size="sm" variant="primary" loading={decide.isPending && decide.variables === true} onClick={() => decide.mutate(true)}>
                Research all {formatNumber(batch.total_rows)}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}

      {batch.failed_rows ? (
        <div className="text-xs">
          <button type="button" className="inline-flex items-center gap-1 font-medium text-danger hover:underline" onClick={() => setShowErrors((shown) => !shown)}>
            <CircleAlert aria-hidden className="size-3.5" /> {batch.failed_rows} row{batch.failed_rows === 1 ? "" : "s"} failed
          </button>
          {showErrors ? (
            <ul className="mt-1.5 flex max-h-40 flex-col gap-1 overflow-y-auto rounded-md bg-surface-raised p-2 text-fg-muted">
              {errors.length ? errors.map((error, index) => <li key={index}>{error}</li>) : <li>The server didn't say why.</li>}
            </ul>
          ) : null}
        </div>
      ) : state === "done" ? (
        <p className="inline-flex items-center gap-1.5 text-xs text-success">
          <CircleCheck aria-hidden className="size-3.5" /> Every row imported
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={!batch.created_companies} onClick={onView}>
          View accounts
        </Button>
        <Button size="sm" variant="ghost" loading={download.isPending && download.variables === "accounts"} onClick={() => download.mutate("accounts")}>
          <Download /> Accounts
        </Button>
        <Button size="sm" variant="ghost" loading={download.isPending && download.variables === "prospects"} onClick={() => download.mutate("prospects")}>
          <Download /> Prospects
        </Button>
      </div>
    </li>
  );
}
