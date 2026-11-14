import type { ProspectListItem, ProspectOptions } from "@/shared/api/generated/model";
import { toCsv } from "@/shared/lib/csv";
import { labelOf } from "@/shared/lib/picklists";
import { emailState, prospectStateLabel, roleOf } from "./agentFields";

/** `tags` is each person's tag names (tags/tagNames.ts); left out when there are none to show. */
export function prospectsCsv(rows: ProspectListItem[], options: ProspectOptions | undefined, tags?: Map<string, string>): string {
  const header = [
    "Name", "Title", "Email", "Email grade", "Campaigns can email", "Do not contact", "Phone", "LinkedIn", "Account", "Account domain", "Status", "Buying role", "Prospecting", "Seniority",
    "Sequence", "Last call", "Calls", "LinkedIn status", "AE", "SDR", "Time zone", "Events", "Next follow-up", "Last touch", "Source", "Added", "Tags",
  ];
  const lines = rows.map((p) => [
    p.name,
    p.title,
    p.email,
    p.email ? emailState(p).label : "",
    p.email ? (p.email_sendable ? "Yes" : "No") : "",
    p.do_not_contact ? "Yes" : "",
    p.phone,
    p.linkedin_url,
    p.account?.name,
    p.account?.domain,
    labelOf(options?.statuses, p.status),
    roleOf(p.buying_role)?.label,
    prospectStateLabel(p.prospect_status),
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
    tags?.get(p.id) ?? "",
  ]);
  return toCsv([header, ...lines]);
}
