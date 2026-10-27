import type { AccountListItem, AccountOptions } from "@/shared/api/generated/model";
import { toCsv } from "@/shared/lib/csv";
import { labelFor } from "./labels";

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
  return toCsv([header, ...lines]);
}
