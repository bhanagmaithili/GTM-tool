/**
 * Bridge to legacy /api/v1 endpoints for actions not yet rebuilt.
 *
 * These carry side effects the rewrite hasn't ported (e.g. parking an account
 * stops its prospects' sequences and removes them from Instantly campaigns),
 * so rebuilt pages call them as-is. Each function is deleted when its module
 * moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

/** Leave the reason out (undefined) to keep the one the account has. */
export function setAccountStatus(accountId: string, status: string | null, reason?: string | null) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/companies/${accountId}`, {
    method: "PUT",
    body: JSON.stringify({ account_status: status, ...(reason === undefined ? {} : { account_status_reason: reason }) }),
  });
}

/** After a rep's Not a fit: its prospects come out of Instantly, which sends outside the CRM's hold. Only for a Not a fit account. */
export function removeNotAFitFromInstantly(accountId: string) {
  return apiFetch<{ removed: number }>(`/api/v1/account-sourcing/companies/${accountId}/instantly-removal`, { method: "POST" });
}

/**
 * From Marketing Inbound (`origin` "marketing") this sets a shared account's marketing AE or SDR and moves only its
 * marketing prospects; anywhere else it sets the account's own owner, and that cascade leaves marketing prospects alone.
 */
export function assignAccount(accountId: string, role: "ae" | "sdr", userId: string | null, origin?: "marketing") {
  return apiFetch<unknown>(`/api/v1/assignments/company/${accountId}${origin ? `?origin=${origin}` : ""}`, {
    method: "PATCH",
    body: JSON.stringify({ role, user_id: userId }),
  });
}

/** Admins, and the marketing role from Marketing Inbound. Carries the classic hand-off rules and sends one summary email per change. */
export function assignAccounts(accountIds: string[], role: "ae" | "sdr", userId: string | null, origin?: "marketing") {
  return apiFetch<unknown>(`/api/v1/assignments/bulk-companies${origin ? `?origin=${origin}` : ""}`, {
    method: "PATCH",
    body: JSON.stringify({ ids: accountIds, role, user_id: userId }),
  });
}

/**
 * A prospect's status. The legacy write path also links a booked meeting to
 * its deal, records disposition history and resets outreach on hand-off.
 */
export function setProspectStatus(prospectId: string, status: string | null, reason: string | null) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/contacts/${prospectId}`, {
    method: "PUT",
    body: JSON.stringify({ account_status: status, account_status_reason: reason }),
  });
}

/** A new SDR starts the prospect's outreach from zero, as on an account hand-off. */
export function assignProspect(prospectId: string, role: "ae" | "sdr", userId: string | null) {
  return apiFetch<unknown>(`/api/v1/assignments/contact/${prospectId}`, {
    method: "PATCH",
    body: JSON.stringify({ role, user_id: userId }),
  });
}

export interface BulkAssignResult {
  updated: number;
  skipped: number;
  /** Accounts whose empty owner slot now follows these prospects. */
  companies_backfilled: number;
}

/** Admins reassign anyone; reps may only claim open slots for themselves or release their own. */
export function assignProspects(prospectIds: string[], role: "ae" | "sdr", userId: string | null) {
  return apiFetch<BulkAssignResult>("/api/v1/assignments/bulk-contacts", {
    method: "PATCH",
    body: JSON.stringify({ ids: prospectIds, role, user_id: userId }),
  });
}

/** A comment on the prospect's timeline; it also nudges a cold account to In progress. */
export function addProspectComment(prospectId: string, body: string) {
  return apiFetch<unknown>("/api/v1/activities/", {
    method: "POST",
    body: JSON.stringify({ type: "comment", source: "manual", content: body, contact_id: prospectId }),
  });
}

// Deal writes keep the classic side effects: stage history, milestones and the
// stage alert email, field-change entries on the timeline, a default next-step
// due date, stakeholder re-linking, and the live refresh of everyone's board.

export interface DealWrite {
  name?: string;
  company_id?: string | null;
  assigned_to_id?: string | null;
  sdr_id?: string | null;
  value?: number | null;
  currency_code?: string | null;
  close_date_est?: string | null;
  close_date?: string | null;
  health?: string | null;
  geography?: string | null;
  source?: string | null;
  is_marketing_lead?: boolean;
  marketing_source?: string | null;
  priority_tag?: string | null;
  commit_to_deal?: boolean;
  meeting_booked_with?: string | null;
  meeting_booked_from?: string | null;
  use_case?: string[];
  next_step?: string | null;
  next_step_due_at?: string | null;
  tags?: string[];
  description?: string | null;
  qualification_reason?: string | null;
  /** Merged key by key on the server, so two people's MEDDPICC edits don't collide. */
  qualification?: Record<string, unknown>;
  /** False when a new AE or SDR on a live deal goes on this deal only, not its account and other live deals (spec 45.5). */
  also_account?: boolean;
}

export function updateDeal(dealId: string, patch: DealWrite) {
  return apiFetch<unknown>(`/api/v1/deals/${dealId}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export interface StageHold {
  doNotTarget?: boolean;
  doNotTargetReason?: string | null;
  revisitDate?: string | null;
  /** What a move into a stage that needs a note has to carry. */
  stageNote?: object | null;
  /** An agent moved it, on a person's say-so: exempt from the note, and the history says who. */
  via?: "zippy";
  /** The Head of Sales approving a request to move a deal that's short of the stage's MEDDPICC, and their note. */
  meddpiccRequestId?: string;
  meddpiccNote?: string;
  /** The Head of Sales or an admin moving it although it's short, and why. */
  moveAnywayReason?: string;
}

/** A spoken stage note, kept until the move that carries it. */
export function uploadStageNoteAudio(audio: Blob) {
  const form = new FormData();
  form.append("audio", new File([audio], `stage-note-${Date.now()}.webm`, { type: audio.type || "audio/webm" }));
  return apiFetch<{ audio_id: string }>("/api/v1/deal-stage-notes/audio", { method: "POST", body: form });
}

/** Closed Lost, Not fit and Cold require a reason; Closed Won and On hold take one optionally. On hold has a revisit date. */
export function moveDeal(dealId: string, stage: string, reason?: string | null, reasonDetail?: string | null, hold: StageHold = {}) {
  return apiFetch<unknown>(`/api/v1/deals/${dealId}/stage`, {
    method: "PATCH",
    body: JSON.stringify({
      stage, reason: reason ?? null, reason_detail: reasonDetail ?? null, do_not_target: Boolean(hold.doNotTarget), do_not_target_reason: hold.doNotTargetReason ?? null, stage_note: hold.stageNote ?? null, via: hold.via ?? null, revisit_date: hold.revisitDate ?? null,
      meddpicc_request_id: hold.meddpiccRequestId ?? null, meddpicc_note: hold.meddpiccNote || null, move_anyway_reason: hold.moveAnywayReason ?? null,
    }),
  });
}

export interface BulkDealChange {
  deal_ids: string[];
  stage?: string;
  reason?: string | null;
  reason_detail?: string | null;
  do_not_target?: boolean;
  do_not_target_reason?: string | null;
  revisit_date?: string | null;
  stage_note?: object | null;
  add_tags?: string[];
  reassign?: boolean;
  assigned_to_id?: string | null;
}

/** Up to 200 deals at a time; every move is checked first and the change is all-or-nothing. */
export function updateDeals(change: BulkDealChange) {
  return apiFetch<{ updated: number }>("/api/v1/deals/bulk-update", { method: "POST", body: JSON.stringify(change) });
}

export interface NewDeal extends DealWrite {
  name: string;
  company_id: string;
  stage?: string;
  /** What makes this a separate deal when the account already has an open one ("Pilot", "GetPaid"). Without it that create is refused. */
  separate_label?: string | null;
}

/** An open deal a new deal would duplicate, and why it looks like one: same account, same domain, shared contact, similar name. */
export interface DuplicateDeal {
  id: string;
  name: string;
  stage: string;
  created_at: string | null;
  separate_label?: string | null;
  why?: string[];
}

/** The open deals a new deal at this account would duplicate, for the warning shown as soon as the account is picked. */
export function similarDeals(companyId: string, name: string, separateLabel?: string) {
  const params = new URLSearchParams({ company_id: companyId });
  if (name) params.set("name", name);
  if (separateLabel) params.set("separate_label", separateLabel);
  return apiFetch<DuplicateDeal[]>(`/api/v1/deals/similar?${params.toString()}`);
}

export function createDeal(deal: NewDeal) {
  return apiFetch<{ id: string }>("/api/v1/deals/", { method: "POST", body: JSON.stringify(deal) });
}

/** Admins only: a soft delete, restorable from Settings → Trash. */
export function deleteDeal(dealId: string) {
  return apiFetch<unknown>(`/api/v1/deals/${dealId}`, { method: "DELETE" });
}

export function addDealComment(dealId: string, body: string) {
  return apiFetch<unknown>(`/api/v1/deals/${dealId}/activities`, { method: "POST", body: JSON.stringify({ body }) });
}

export function linkDealContact(dealId: string, contactId: string, role?: string | null) {
  return apiFetch<unknown>(`/api/v1/deals/${dealId}/contacts`, {
    method: "POST",
    body: JSON.stringify({ contact_id: contactId, role: role ?? null }),
  });
}

export function unlinkDealContact(dealId: string, contactId: string) {
  return apiFetch<unknown>(`/api/v1/deals/${dealId}/contacts/${contactId}`, { method: "DELETE" });
}

export interface SearchHit {
  id: string;
  kind: string;
  title: string;
  subtitle?: string;
  meta?: string;
  link: string;
}

export interface SearchSection {
  key: string;
  label: string;
  items: SearchHit[];
}

/** Accounts, prospects, deals, meetings and more, ranked by the legacy global search. */
export function globalSearch(query: string, signal?: AbortSignal) {
  return apiFetch<{ query: string; sections: SearchSection[] }>(`/api/v1/search/global?q=${encodeURIComponent(query)}`, { signal });
}

export interface AppNotification {
  id: string;
  type: string;
  title: string;
  body?: string;
  action_payload?: Record<string, unknown>;
  read_at?: string | null;
  dismissed_at?: string | null;
  accepted_at?: string | null;
  created_at: string;
}

export const notifications = {
  list: () => apiFetch<AppNotification[]>("/api/v1/notifications/?limit=30"),
  unreadCount: () => apiFetch<{ unread: number }>("/api/v1/notifications/unread/count"),
  markRead: (id: string) => apiFetch<AppNotification>(`/api/v1/notifications/${id}/read`, { method: "POST" }),
  dismiss: (id: string) => apiFetch<AppNotification>(`/api/v1/notifications/${id}/dismiss`, { method: "POST" }),
  dismissAll: () => apiFetch<{ dismissed: number }>("/api/v1/notifications/dismiss-all", { method: "POST" }),
  accept: (id: string) =>
    apiFetch<{ notification: AppNotification; deal_id?: string }>(`/api/v1/notifications/${id}/accept`, { method: "POST" }),
};

/** Every open deal at this account, for choosing one to merge into another. */
export function openDealsAt(companyId: string) {
  return apiFetch<DuplicateDeal[]>(`/api/v1/deals/similar?company_id=${encodeURIComponent(companyId)}&include_labelled=true`);
}

export interface MergePreview {
  survivor: { id: string; name: string; stage: string };
  other: { id: string; name: string; stage: string };
  moves: Record<string, number>;
  fills: string[];
  undo_days: number;
}

export interface DealMerge {
  id: string;
  survivor_id: string;
  loser_id: string;
  survivor_name: string | null;
  other_name: string | null;
  merged_by: string | null;
  merged_at: string;
  undo_until: string;
  undone_at: string | null;
  can_undo: boolean;
  moved: Record<string, number>;
}

/** What merging the other deal into this one would move. Only the Head of Sales and admins. */
export function previewMerge(dealId: string, otherId: string) {
  return apiFetch<MergePreview>(`/api/v2/deals/${dealId}/merge-preview?other_id=${encodeURIComponent(otherId)}`);
}

export function mergeDeals(dealId: string, otherId: string) {
  return apiFetch<DealMerge>(`/api/v2/deals/${dealId}/merge`, { method: "POST", body: JSON.stringify({ other_id: otherId }) });
}

export function dealMerges(dealId: string) {
  return apiFetch<DealMerge[]>(`/api/v2/deals/${dealId}/merges`);
}

export function undoMerge(mergeId: string) {
  return apiFetch<DealMerge>(`/api/v2/deals/merges/${mergeId}/undo`, { method: "POST" });
}
