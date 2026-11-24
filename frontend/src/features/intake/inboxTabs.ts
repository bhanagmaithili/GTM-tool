import type { InboundLead } from "@/shared/api/generated/model";
import { apiFetch } from "@/shared/api/http";

/*
 * The inbox's four tabs, the Assigned tab's two tags and the Tests filter. All derived on the server from the stored
 * statuses (nothing in inbound_leads.status changed). The fields below are typed here until the generated client is
 * regenerated from the backend's OpenAPI; they only add to InboundLead and Inbox, so the file stays correct after that.
 */

export type InboxTab = "new" | "assigned" | "closed" | "duplicates";
export type TagFilter = "pending" | "active";
export type TestsFilter = "hide" | "include" | "only";

export const TABS: { value: InboxTab; label: string }[] = [
  { value: "new", label: "New" },
  { value: "assigned", label: "Assigned" },
  { value: "closed", label: "Not a fit" },
  { value: "duplicates", label: "Duplicates" },
];

/** The words for the Assigned tags. The server decides which one a lead has; this only names them. */
export const TAG_LABEL: Record<TagFilter, string> = { pending: "Pending account activation", active: "Active account / deal" };

type Person = { id: string; name: string };

export interface TabFields {
  /** The SDR it was given to: shown to everyone who sees the inbox. */
  assigned_to?: Person | null;
  /** The deal owner (AE) of its account, when there is one. */
  ae?: Person | null;
  tag?: TagFilter | null;
  tag_why?: string | null;
  /** You may approve this lead's account from here (Account Research's own approval). */
  can_activate?: boolean;
  activation_section?: "sales" | "partner" | null;
  /** Not a fit tab: the qualifying agent's verdict or a person's decision. */
  closed_by?: "agent" | "person" | null;
}
export type TabLead = InboundLead & TabFields;

export interface TabCounts {
  tab_counts?: Record<string, number>;
  tag_counts?: Record<string, number>;
}

const OLD_STATUS: Record<string, InboxTab> = { pending: "new", marketing_lead: "assigned", accepted: "assigned", converted: "assigned", not_a_fit: "closed", rejected: "closed", duplicate: "duplicates" };

/** The tab a bookmarked or linked ?status=... opens, so old links (the duplicate nudge's, for one) still land in the right place. */
export const tabOfStatus = (status: string | null | undefined): InboxTab | null => (status ? (OLD_STATUS[status] ?? null) : null);

/** Annie approves a pending lead's account: the same approval as Account Research, which moves it to the Account Backlog. */
export function activateLeadAccount(id: string): Promise<{ approved: boolean; company?: string | null; note?: string | null }> {
  return apiFetch(`/api/v2/intake/leads/${id}/activate`, { method: "POST" });
}

/** Who the lead is with, in one line: "SDR Mahesh · AE Olive Owner". */
export function holders(lead: TabFields): string | null {
  const parts = [lead.assigned_to ? `SDR ${lead.assigned_to.name}` : null, lead.ae ? `AE ${lead.ae.name}` : null].filter(Boolean);
  return parts.length ? parts.join(" · ") : null;
}

/** Not a fit tab (key "closed"): who closed it and why. */
export function closedLine(lead: TabFields & Pick<InboundLead, "reason" | "decided_by">): string {
  const who = lead.closed_by === "agent" ? "Not a fit, by the qualifying agent" : lead.decided_by ? `Not a fit, by ${lead.decided_by.name}` : "Not a fit";
  return lead.reason ? `${who}: ${lead.reason}` : who;
}
