/**
 * Bridge to the classic /api/v1 Instantly campaign list, which the sequence builder's
 * "Add to an Instantly campaign" step picks from. Everything else about sequences is /api/v2.
 */
import { apiFetch } from "./http";

export interface InstantlyCampaign {
  id: string;
  name: string;
  status?: number | string | null;
}

/** The live campaign list from Instantly (not stored in the CRM). */
export function listInstantlyCampaigns() {
  return apiFetch<{ campaigns: InstantlyCampaign[] }>("/api/v1/outreach/instantly/campaigns");
}
