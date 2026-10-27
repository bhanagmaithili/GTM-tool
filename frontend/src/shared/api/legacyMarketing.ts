/**
 * Bridge to the classic /api/v1 marketing writes the rebuilt Marketing Inbound
 * still needs: moving event-tagged records into Marketing Inbound (and back),
 * and adding a lead whose company isn't in the CRM yet. The classic server owns
 * their side effects (the marketing alert email, the new account's research).
 * Each function goes when its write moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

export interface EventTagOption {
  event: string;
  accounts: number;
  prospects: number;
}

export interface EventTagOptions {
  events: EventTagOption[];
  /** Already moved by earlier imports, and so movable back. */
  moved_accounts: number;
  moved_prospects: number;
}

export interface EventTagMove {
  dry_run: boolean;
  accounts: number;
  prospects: number;
  accounts_with_deals: number;
}

/** Admins only: every event tag with how many sales-side accounts and prospects carry it. */
export function eventTagOptions() {
  return apiFetch<EventTagOptions>("/api/v1/marketing/event-move/options");
}

/** Tagged accounts (with all their prospects) and tagged prospects become Marketing Inbound leads. `dryRun` only counts. */
export function moveEventTags(events: string[], dryRun: boolean) {
  return apiFetch<EventTagMove>("/api/v1/marketing/event-move", { method: "POST", body: JSON.stringify({ events, dry_run: dryRun }) });
}

/** Puts every record an event-tag import moved back where it was. */
export function undoEventTagMoves() {
  return apiFetch<{ accounts: number; prospects: number }>("/api/v1/marketing/event-move/undo", { method: "POST" });
}

export interface LeadWithNewAccount {
  account_name: string;
  website: string;
  marketing_channel: string;
  first_name: string;
  last_name: string;
  email?: string | null;
  phone?: string | null;
  title?: string | null;
  linkedin_url?: string | null;
}

/**
 * Admins only. Creates the company as a Marketing Inbound account (its research
 * and enrichment start, as for any account added by hand) and the lead on it.
 */
export function addLeadWithNewAccount(lead: LeadWithNewAccount) {
  return apiFetch<{ id: string }>("/api/v1/marketing/prospects/with-account", { method: "POST", body: JSON.stringify(lead) });
}
