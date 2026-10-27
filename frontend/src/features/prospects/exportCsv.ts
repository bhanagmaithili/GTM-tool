import type { ProspectListItem, ProspectOptions } from "@/shared/api/generated/model";
import { toCsv } from "@/shared/lib/csv";
import { labelOf } from "@/shared/lib/picklists";

export function prospectsCsv(rows: ProspectListItem[], options: ProspectOptions | undefined): string {
  const header = [
    "Name", "Title", "Email", "Email verified", "Phone", "LinkedIn", "Account", "Account domain", "Status", "Persona", "Seniority",
    "Sequence", "Last call", "Calls", "LinkedIn status", "AE", "SDR", "Time zone", "Events", "Next follow-up", "Last touch", "Source", "Added",
  ];
  const lines = rows.map((p) => [
    p.name,
    p.title,
    p.email,
    p.email ? (p.email_verified ? "Yes" : "No") : "",
    p.phone,
    p.linkedin_url,
    p.account?.name,
    p.account?.domain,
    labelOf(options?.statuses, p.status),
    labelOf(options?.personas, p.persona),
    p.seniority,
    labelOf(options?.sequence_statuses, p.sequence_status),
    labelOf(options?.call_outcomes, p.call_disposition),
    p.calls,
    labelOf(options?.linkedin_statuses, p.linkedin_status),
    p.owner?.name,
    p.sdr?.name,
    p.timezone,
    p.events.join("; "),
    p.next_followup_at?.slice(0, 16).replace("T", " "),
    p.last_touch_at?.slice(0, 10),
    p.lead_origin === "marketing" ? "Marketing" : "Sales",
    p.created_at.slice(0, 10),
  ]);
  return toCsv([header, ...lines]);
}
