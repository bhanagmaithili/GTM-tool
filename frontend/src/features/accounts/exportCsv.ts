import type { AccountListItem, AccountOptions } from "@/shared/api/generated/model";
import { labelFor } from "./labels";

// A cell starting with these runs as a formula in spreadsheets; prefix it so it stays text.
const FORMULA = /^[=+\-@\t\r]/;

function cell(value: string | number | null | undefined): string {
  let text = value === null || value === undefined ? "" : String(value);
  if (FORMULA.test(text)) text = `'${text}`;
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function accountsCsv(rows: AccountListItem[], options: AccountOptions | undefined): string {
  const header = ["Account", "Domain", "ICP tier", "ICP score", "Status", "Disposition", "AE", "SDR", "Prospects", "Industry", "Headquarters", "Employees", "Source", "Added"];
  const lines = rows.map((a) => [
    a.name,
    a.domain,
    labelFor(options?.tiers, a.icp_tier),
    a.icp_score,
    labelFor(options?.statuses, a.account_status),
    labelFor(options?.dispositions, a.disposition),
    a.owner?.name,
    a.sdr?.name,
    a.prospect_count,
    a.industry,
    a.headquarters,
    a.employee_count,
    a.lead_origin === "marketing" ? "Marketing" : "Sales",
    a.created_at.slice(0, 10),
  ]);
  return [header, ...lines].map((line) => line.map(cell).join(",")).join("\r\n");
}

/** Save text as a CSV file; the BOM makes Excel read UTF-8 names correctly. */
export function downloadCsv(filename: string, csv: string) {
  const url = URL.createObjectURL(new Blob(["﻿", csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
