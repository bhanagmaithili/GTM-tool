import type { QueueKind } from "./queue/types";

export type DayPersona = "sdr" | "ae" | "ops" | "sales_lead" | "owner" | "marketing_lead" | "marketing";

const PERSONAS: Record<string, DayPersona> = {
  ceo: "owner",
  superadmin: "owner",
  sales_head: "sales_lead",
  admin: "ops",
  marketing_head: "marketing_lead",
  marketing: "marketing",
  ae: "ae",
};

/** Whose day this is, by role. An agency owner or a role we don't know gets the SDR's view, the narrowest of the selling ones. */
export function dayPersona(role: string | null | undefined): DayPersona {
  return PERSONAS[role ?? ""] ?? "sdr";
}

/** The reviewer's rows add to anyone's day who reviews, but the Head of Sales and the CEO only hold the capability by being admins. */
export function showsReviewerRows(persona: DayPersona, isMe: boolean, canSales: boolean, canPartner: boolean): boolean {
  return isMe && persona !== "owner" && persona !== "sales_lead" && (canSales || canPartner);
}

// SDRs own Reprospect and Cold: deal hygiene isn't theirs, and SDR pay doesn't depend on it.
const DEAL_WORK: QueueKind[] = ["deal_move", "cooling", "close_date", "qualify", "missing_notes", "meddpicc", "move_ask"];
const LEADS_ONLY: QueueKind[] = ["pricing", "escalation"];
const SELLING: QueueKind[] = [...DEAL_WORK, ...LEADS_ONLY, "needs_you", "fit_account", "no_campaign", "deal_drafts", "campaign_steps", "reply", "suggestion", "new_lead", "intent", "update_asked", "log_outcome", "link_account"];

export interface DayConfig {
  hides: ReadonlySet<QueueKind>;
  /** The Head of Sales' and owners' block above their own queue. */
  team: boolean;
  /** Marketing's numbers: "own" for the block on the page, "line" for an owner's one line. */
  inbound: "own" | "line" | null;
  /** Holds deals, drafts and a plan, so the page asks for them. */
  sells: boolean;
}

export const DAY: Record<DayPersona, DayConfig> = {
  sdr: { hides: new Set([...DEAL_WORK, ...LEADS_ONLY]), team: false, inbound: null, sells: true },
  ae: { hides: new Set(LEADS_ONLY), team: false, inbound: null, sells: true },
  ops: { hides: new Set(LEADS_ONLY), team: false, inbound: null, sells: true },
  sales_lead: { hides: new Set(), team: true, inbound: null, sells: true },
  owner: { hides: new Set(), team: true, inbound: "line", sells: true },
  marketing_lead: { hides: new Set(SELLING), team: false, inbound: "own", sells: false },
  marketing: { hides: new Set(SELLING), team: false, inbound: "own", sells: false },
};
