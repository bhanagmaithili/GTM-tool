/** The panel's writes that have no generated client yet: classic /api/v1 endpoints the CRM itself uses. */
import { apiFetch } from "@/shared/api/http";

/** Save the LinkedIn profile on the prospect it belongs to, so next time it matches straight away. */
export function linkProfile(prospectId: string, linkedinUrl: string) {
  return apiFetch<unknown>(`/api/v1/contacts/${prospectId}`, { method: "PUT", body: JSON.stringify({ linkedin_url: linkedinUrl }) });
}

export type SignalType = "jobs" | "news" | "funding" | "pr";

/** A buying signal on the account, from the page the rep is reading (a job post, news, a launch). */
export function saveSignal(signal: { company_id: string; signal_type: SignalType; title: string; url: string; source: "linkedin" | "manual" }) {
  return apiFetch<{ id: string }>("/api/v1/signals/", { method: "POST", body: JSON.stringify(signal) });
}
