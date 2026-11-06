import { Download, FileSpreadsheet } from "lucide-react";
import { useState, type ChangeEvent } from "react";

import { isApiError } from "@/shared/api/http";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { Badge, Button, toast } from "@/shared/ui";
import { dryRunPartnershipsImport, partnershipsTemplate, type ImportDryRun } from "./partnershipsImportApi";

const TAG_LABELS: Record<string, string> = { partner_types: "Partner types", platforms: "Platforms", tier: "Tier", motion: "Motion", source: "Source" };

/** Settings > Migration > Partnerships (spec 46.17): the template, and a dry run of a filled one. Nothing is created from here yet. */
export function MigrationPartnerships() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportDryRun | null>(null);
  const [name, setName] = useState("");

  const download = async () => {
    try {
      const url = URL.createObjectURL(await partnershipsTemplate());
      const link = Object.assign(document.createElement("a"), { href: url, download: "partnerships-migration-template.xlsx" });
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The template didn't download");
    }
  };
  const check = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy(true);
    try {
      setResult(await dryRunPartnershipsImport(file));
      setName(file.name);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That file didn't open");
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard
      tour="migration-partnerships"
      title="Partnerships"
      icon={<FileSpreadsheet aria-hidden className="size-4 text-fg-muted" />}
      description="The partner deals running offline: fill the template, upload it and read the dry run. Nothing is created from here yet."
      actions={
        <Button size="sm" variant="secondary" onClick={() => void download()}>
          <Download aria-hidden className="size-3.5" /> Template
        </Button>
      }
    >
      <div className="flex flex-col gap-3 px-4 py-3 text-sm">
        <label className="flex flex-wrap items-center gap-2">
          <span className="text-fg-muted">Check a filled template (.xlsx)</span>
          <input type="file" accept=".xlsx" disabled={busy} onChange={(event) => void check(event)} aria-label="Upload a filled template" />
        </label>
        {result ? (
          <div className="flex flex-col gap-2" aria-live="polite">
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-fg">{name}</span>
              <Badge tone={result.ready ? "success" : "warning"}>{result.ready ? "Clean: ready for an import" : `${result.errors} to fix`}</Badge>
              {result.unmatched ? <Badge tone="neutral">{result.unmatched} sales deals not matched</Badge> : null}
            </p>
            <ul className="divide-y divide-line-subtle">
              {result.tabs.map((tab) => (
                <li key={tab.tab} className="py-2">
                  <p className="text-fg">
                    {tab.tab}: {tab.found ? `${tab.rows} rows, ${tab.create} to create, ${tab.update} to update${tab.skipped ? `, ${tab.skipped} example skipped` : ""}` : "no tab with this name"}
                  </p>
                  {tab.issues.length ? (
                    <ul className="mt-1 list-disc pl-5 text-xs text-fg-muted">
                      {tab.issues.slice(0, 30).map((issue, index) => (
                        <li key={`${issue.row}-${index}`} className={issue.kind === "error" ? "text-danger" : undefined}>
                          Row {issue.row}: {issue.message}
                        </li>
                      ))}
                      {tab.issues.length > 30 ? <li>And {tab.issues.length - 30} more.</li> : null}
                    </ul>
                  ) : null}
                </li>
              ))}
            </ul>
            {Object.keys(result.new_tags).length ? (
              <p className="text-xs text-fg-muted">
                New values the import would add to the lists: {Object.entries(result.new_tags).map(([key, values]) => `${TAG_LABELS[key] ?? key}: ${values.join(", ")}`).join("; ")}.
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
    </SettingsCard>
  );
}
