import type { InboundLead } from "@/shared/api/generated/model";
import { apiFetch } from "@/shared/api/http";

/*
 * Which side a marketing lead is on (R24 part B): Sales, Partnership, or Unclear until a person decides. The server
 * sends the fields below on every lead and takes POST /intake/leads/{id}/side; this file types them locally until the
 * generated client is regenerated from the backend's OpenAPI, and stays correct after that (it only adds fields).
 */

export type LeadSide = "sales" | "partnership" | "unclear";
export type PartnerFit = "strong" | "possible" | "weak";

export interface LeadSideFields {
  side?: LeadSide | null;
  motion?: string | null;
  also_partner?: boolean;
  partner_fit?: PartnerFit | null;
  side_set_by?: { id: string; name: string } | null;
  /** A partnership lead nobody has acted on in 24 hours. */
  late?: boolean;
  /** How important the lead looks, from the qualifier: A, B or C (any other word is shown as text); null = not said. */
  importance?: string | null;
  importance_reason?: string | null;
}

export type SidedLead = InboundLead & LeadSideFields;

export const MOTION_NAMES: Record<string, string> = { M1: "Enterprise", M2: "Mid-market & SMB", M3: "SI partners", M4: "Support automation", M5: "Partners" };
export const SALES_MOTIONS = ["M1", "M2", "M4"] as const;
export const PARTNER_MOTIONS = ["M3", "M5"] as const;
export const DEFAULT_MOTION: Record<"sales" | "partnership", string> = { sales: "M1", partnership: "M3" };

export const motionName = (motion: string) => (MOTION_NAMES[motion] ? `${motion} ${MOTION_NAMES[motion]}` : motion);

const SIDE_NAME: Record<LeadSide, string> = { sales: "Sales", partnership: "Partnership", unclear: "Unclear" };

/** "Partnership · M3 SI partners", "Sales · M2 Mid-market & SMB", "Unclear"; null for a lead nobody has asked about (it reads as Sales). */
export function sideLabel(lead: LeadSideFields): string | null {
  if (!lead.side) return null;
  return [SIDE_NAME[lead.side], lead.motion ? motionName(lead.motion) : null].filter(Boolean).join(" · ");
}

export const partnerFitLabel: Record<PartnerFit, string> = { strong: "Strong partner fit", possible: "Possible partner fit", weak: "Weak partner fit" };

/** The badge for an importance: always the word (A red, B amber, C grey); an unknown word is shown as it came, in grey. */
export function importanceTag(importance: string | null | undefined): { label: string; color: "red" | "amber" | "gray" } | null {
  const value = importance?.trim();
  if (!value) return null;
  const color = value.toUpperCase() === "A" ? "red" : value.toUpperCase() === "B" ? "amber" : "gray";
  return { label: `Importance ${value.length === 1 ? value.toUpperCase() : value}`, color };
}

export const IMPORTANCE_FILTERS = [{ value: "A", label: "Importance A" }, { value: "B", label: "Importance B" }, { value: "C", label: "Importance C" }, { value: "none", label: "No importance" }] as const;

/** Whether "Which side?" is offered: only on a lead still waiting, as the server only moves those. */
export const canMoveSide = (lead: Pick<InboundLead, "status">, canTriage: boolean) => canTriage && lead.status === "pending";

/** Move a lead to a side. Without a motion Sales takes M1 and Partnership M3 on the server; Unclear clears the motion. */
export function setLeadSide(id: string, side: LeadSide, motion?: string | null): Promise<void> {
  return apiFetch<void>(`/api/v2/intake/leads/${id}/side`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(side === "unclear" ? { side } : { side, motion: motion ?? DEFAULT_MOTION[side] }),
  });
}

/** The "side" the inbox asks the server for: the Sales inbox asks for sales or unclear, the Partnerships inbox for partnership. */
export type InboxSide = "sales" | "unclear" | "partnership";
