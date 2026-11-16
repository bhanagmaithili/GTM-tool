import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useRef, useState } from "react";

import { apiFetch } from "@/shared/api/http";
import { getListMarketingSignalsQueryKey, useUploadRecotapAccounts } from "@/shared/api/generated/intent/intent";
import type { RecotapUploadResult } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, Select, toast } from "@/shared/ui";

const asUpload = (file: File) => file as unknown as string;

function Summary({ result }: { result: RecotapUploadResult }) {
  if (result.disabled) return <p className="text-sm text-warning">Marketing signals are switched off, so nothing was kept. An admin turns them on in Settings, Workspace, Agents, Intent tracking, Marketing signals.</p>;
  return (
    <div className="flex flex-col gap-2 text-sm">
      <p className="font-medium text-fg">
        {result.dry_run ? "Check: " : "Done: "}
        {formatNumber(result.rows)} rows. {formatNumber(result.stored ?? 0)} {result.dry_run ? "would be kept" : "kept"} ({formatNumber(result.on_account ?? 0)} on an account, {formatNumber(result.unmatched ?? 0)} waiting in triage),{" "}
        {formatNumber(result.duplicates ?? 0)} already there, {formatNumber(result.bad ?? 0)} refused.
      </p>
      {result.notes?.length ? (
        <ul className="list-disc pl-5 text-fg-muted">
          {result.notes.map((note) => (
            <li key={`${note.row}-${note.reason}`}>
              Row {note.row}: {note.reason}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Recotap engaged and visiting accounts: upload the export (check first); each row becomes one signal on its account. Nothing is sent and no alert is made. */
export function RecotapUploadCard() {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState<"ad_engagement" | "high_intent_page_visit">("ad_engagement");
  const [result, setResult] = useState<RecotapUploadResult | null>(null);
  const upload = useUploadRecotapAccounts();
  const status = useQuery({ queryKey: ["marketing-signals-status"], queryFn: () => apiFetch<{ enabled: boolean }>("/api/v2/intent/marketing-signals/status", { method: "GET" }) });

  const send = async (dryRun: boolean) => {
    if (!file) return;
    try {
      const done = await upload.mutateAsync({ data: { file: asUpload(file) }, params: { dry_run: dryRun, kind } });
      setResult(done);
      if (!dryRun && !done.disabled) {
        toast.success("Recotap signals added");
        setFile(null);
        if (input.current) input.current.value = "";
        void queryClient.invalidateQueries({ queryKey: getListMarketingSignalsQueryKey() });
      }
    } catch {
      toast.error("Couldn't read that file. It needs a domain column.");
    }
  };

  return (
    <Card>
      <CardHeader title="Recotap accounts" />
      <CardBody className="flex flex-col gap-3">
        {status.data ? (
          <p className={status.data.enabled ? "text-sm font-medium text-success" : "text-sm font-medium text-warning"}>
            {status.data.enabled
              ? "Marketing signals: On. Added rows are kept on their accounts."
              : "Marketing signals: Off. You can still check a file, but nothing is kept while the switch is off. An admin turns it on in Intent settings."}
          </p>
        ) : null}
        <p className="text-sm text-fg-muted">
          A Recotap export of engaged or visiting accounts: a domain column, and optionally account name, activity type, date, campaign, page, score and journey stage. Each row becomes one signal on that account, once. Check it first: nothing is kept until you add it.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={input}
            type="file"
            accept=".csv,text/csv"
            aria-label="Recotap file"
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setResult(null);
            }}
            className="max-w-full text-sm file:mr-3 file:rounded-md file:border file:border-border file:bg-surface file:px-3 file:py-1.5 file:text-sm"
          />
          <div className="w-56">
            <Select aria-label="Rows without a type are" value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>
              <option value="ad_engagement">Rows are ad engagement</option>
              <option value="high_intent_page_visit">Rows are website visits</option>
            </Select>
          </div>
          <Button size="sm" variant="secondary" disabled={!file || upload.isPending} onClick={() => void send(true)}>
            <FileUp /> Check the file
          </Button>
          <Button size="sm" disabled={!file || upload.isPending || !result?.dry_run || result.disabled || !result.stored} onClick={() => void send(false)}>
            Add {result?.dry_run && result.stored ? formatNumber(result.stored) : ""} signals
          </Button>
        </div>
        {result ? <Summary result={result} /> : null}
      </CardBody>
    </Card>
  );
}
