import { Download, FileUp } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { importProspects, type ProspectImport } from "@/shared/api/legacyProspects";
import { downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Spinner, Tag, toast } from "@/shared/ui";
import { useRefreshProspects } from "./useRefreshProspects";

const COLUMNS = ["Company Name", "Domain", "First Name", "Last Name", "Title", "Email", "LinkedIn URL", "Mobile Phone", "Direct Phone", "SDR", "AE", "Event"];
const SAMPLE = ["Acme Corp", "acme.com", "Ana", "Ruiz", "Director of Implementation", "ana.ruiz@acme.com", "https://linkedin.com/in/anaruiz", "+1 512 555 0100", "", "", "", ""];

function Tile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-line px-3 py-2">
      <div className="text-xs text-fg-muted">{label}</div>
      <div className="text-lg font-semibold text-fg tabular-nums">{formatNumber(value)}</div>
    </div>
  );
}

function List({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h3 className="text-xs font-medium text-fg-muted">{title}</h3>
      {children}
    </section>
  );
}

interface Props {
  onClose: () => void;
  isAdmin: boolean;
  origin?: "marketing";
}

/** Upload a spreadsheet of prospects; they're matched to accounts and deduped by email. */
export function UploadProspectsDialog({ onClose, isAdmin, origin }: Props) {
  const refresh = useRefreshProspects();
  const input = useRef<HTMLInputElement>(null);
  const [createAccounts, setCreateAccounts] = useState(origin === "marketing");
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState<ProspectImport | null>(null);

  const template = () => {
    const columns = origin === "marketing" ? [...COLUMNS, "Channel"] : COLUMNS;
    const sample = origin === "marketing" ? [...SAMPLE, "Google Ads"] : SAMPLE;
    downloadCsv("beacon-prospect-upload-template.csv", toCsv([columns, sample]));
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    try {
      setResult(await importProspects(file, createAccounts, origin));
      refresh();
    } catch (error) {
      const message = error instanceof Error ? error.message : "The upload failed";
      toast.error(message, {
        description: /no rows/i.test(message) ? "Check the header names match the template, and re-save Apollo or Excel exports as CSV (UTF-8)." : undefined,
      });
    } finally {
      setUploading(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !uploading && onClose()}
      className="w-[min(40rem,calc(100vw-2rem))]"
      title={result ? "Upload finished" : "Upload prospects"}
      description={result ? result.message : "A .csv or .xlsx with one person per row. Existing prospects (same email) are updated, never duplicated."}
      footer={
        result ? (
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        ) : (
          <>
            <Button variant="ghost" className="mr-auto" onClick={template}>
              <Download /> Template
            </Button>
            <input ref={input} type="file" accept=".csv,.xlsx" className="hidden" aria-label="Spreadsheet" onChange={(e) => void upload(e.target.files?.[0])} />
            <Button variant="primary" loading={uploading} onClick={() => input.current?.click()}>
              <FileUp /> Choose a file
            </Button>
          </>
        )
      }
    >
      {result ? (
        <div className="flex flex-col gap-4 text-sm">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
            <Tile label="Rows" value={result.imported_rows} />
            <Tile label="Added" value={result.created_count} />
            <Tile label="Updated" value={result.updated_count} />
            <Tile label="Warnings" value={result.warning_count} />
            <Tile label="Skipped" value={result.skipped_count} />
          </div>
          {result.created_companies.length ? (
            <List title={`New accounts created (${result.created_company_count})`}>
              <p className="text-fg-muted">{result.created_companies.map((a) => a.name ?? a.company_name ?? a.domain).filter(Boolean).join(", ")}</p>
            </List>
          ) : null}
          {result.existing_companies.length ? (
            <List title={`Matched to accounts already here (${result.existing_company_count})`}>
              <div className="flex flex-wrap gap-1">
                {result.existing_companies.slice(0, 30).map((a, index) => (
                  <Tag key={`${a.name}-${index}`}>{a.name ?? a.company_name ?? a.domain}</Tag>
                ))}
              </div>
            </List>
          ) : null}
          {result.missing_companies.length ? (
            <List title={`Added without an account: their company isn't in the CRM (${result.missing_company_count})`}>
              <p className="text-fg-muted">{result.missing_companies.map((a) => a.company_name ?? a.name ?? a.domain).filter(Boolean).slice(0, 20).join(", ")}</p>
              {isAdmin ? (
                <Link to="/accounts/find" className="text-accent hover:underline">
                  Add these accounts, then map the prospects to them
                </Link>
              ) : (
                <p className="text-fg-muted">Ask an admin to add these accounts; the prospects can then be mapped to them.</p>
              )}
            </List>
          ) : null}
          {result.conflict_details.length ? (
            <List title={`Emails already on a different account (${result.conflict_count}): left as they are`}>
              <ul className="list-disc pl-4 text-fg-muted">
                {result.conflict_details.slice(0, 10).map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </List>
          ) : null}
        </div>
      ) : uploading ? (
        <p className="flex items-center gap-2 text-sm text-fg-muted">
          <Spinner /> Uploading and matching accounts…
        </p>
      ) : (
        <div className="flex flex-col gap-3 text-sm text-fg-muted">
          <p>Columns: {COLUMNS.join(", ")}{origin === "marketing" ? ", Channel" : ""}. Only Company Name and a name or email are needed.</p>
          {isAdmin && origin !== "marketing" ? (
            <label className="flex items-center gap-2 text-fg">
              <input type="checkbox" className="accent-accent" checked={createAccounts} onChange={(e) => setCreateAccounts(e.target.checked)} />
              Create accounts that aren&apos;t in the CRM yet
            </label>
          ) : null}
        </div>
      )}
    </Dialog>
  );
}
