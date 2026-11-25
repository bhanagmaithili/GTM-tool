import { useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { getListPartnerAccountsQueryKey, useImportPartnerAccounts } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { PartnerImportResult } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { datedFilename, downloadBlob, toCsv } from "@/shared/lib/csv";
import { Button, Dialog, toast } from "@/shared/ui";

const TEMPLATE = ["Account", "Domain", "Partner AE", "Partner SDR", "Partner type", "Platforms", "Tier", "Motion", "Source"];
const EXAMPLE = ["Infosys", "infosys.com", "shahruk@beacon.li", "", "GSI", "SAP; Oracle", "A", "M3", ""];

/** A CSV or XLSX of partner accounts. Each row stands on its own: the good ones are made, a refused one is named with why. */
export function ImportPartnerAccountsDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<PartnerImportResult | null>(null);
  const upload = useImportPartnerAccounts({
    mutation: {
      onSuccess: (done) => {
        void queryClient.invalidateQueries({ queryKey: getListPartnerAccountsQueryKey() });
        setResult(done);
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't import that file"),
    },
  });
  const template = () => downloadBlob(datedFilename("partner-accounts-template"), new Blob(["﻿", toCsv([TEMPLATE, EXAMPLE])], { type: "text/csv;charset=utf-8" }));

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Import partner accounts"
      description="A company already in the CRM is used as it is. A company that is already a partner account is skipped. New companies are saved with no research or lookups."
      footer={
        result ? (
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        ) : (
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="primary" loading={upload.isPending} disabled={!file} onClick={() => file && upload.mutate({ data: { file: file as unknown as string } })}>
              <Upload /> Import
            </Button>
          </>
        )
      }
    >
      {result ? (
        <div className="flex flex-col gap-3 text-sm" data-testid="partner-import-result">
          <p className="font-medium text-fg">{`${result.created} added, ${result.already} already partner accounts, ${result.refused.length} refused`}</p>
          {result.refused.length ? (
            <ul className="flex max-h-64 flex-col gap-1.5 overflow-y-auto rounded-md border border-line p-3">
              {result.refused.map((row) => (
                <li key={row.row} className="text-fg-muted">
                  <span className="font-medium text-fg">{`Row ${row.row}${row.name ? `, ${row.name}` : ""}: `}</span>
                  {row.reason}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : (
        <div className="flex flex-col gap-3 text-sm">
          <input ref={input} type="file" accept=".csv,.xlsx" className="sr-only" aria-label="Choose a CSV or XLSX file" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
          <button type="button" onClick={() => input.current?.click()} className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-line px-4 py-7 text-center transition-colors hover:bg-surface-raised">
            <FileSpreadsheet aria-hidden className="size-6 text-fg-muted" />
            {file ? (
              <span className="font-medium text-fg">{file.name}</span>
            ) : (
              <>
                <span className="font-medium text-fg">Choose a CSV or XLSX file</span>
                <span className="text-fg-muted">Account, Domain and Partner AE are needed on every row.</span>
              </>
            )}
          </button>
          <p className="text-fg-muted">
            Columns it reads: {TEMPLATE.join(", ")}. The AE and SDR are work emails; several platforms are separated by a semicolon.{" "}
            <button type="button" className="font-medium text-accent hover:underline" onClick={template}>
              Download a template
            </button>
          </p>
        </div>
      )}
    </Dialog>
  );
}
