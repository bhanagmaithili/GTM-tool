import type { MeRead, PersonRef } from "@/shared/api/generated/model";
import { isMarketingRole } from "@/shared/session/marketing";

type Owned = { owner: PersonRef | null; sdr: PersonRef | null; lead_origin?: string | null };

const REP_ROLES = new Set(["ae", "sdr"]);

export function isRep(me: MeRead | undefined): boolean {
  return Boolean(me && REP_ROLES.has(me.role));
}

/** The marketing role works the prospects with the marketing mark as an admin would (main's rule). */
function marketingLead(me: MeRead | undefined, prospect: { lead_origin?: string | null }): boolean {
  return isMarketingRole(me) && prospect.lead_origin === "marketing";
}

/** The server's rule: the prospect's AE or SDR, an admin, or the marketing role on a marketing lead. View-as is read-only. */
export function canEditProspect(me: MeRead | undefined, prospect: Owned): boolean {
  return Boolean(
    me && !me.view_only && (me.is_admin || marketingLead(me, prospect) || prospect.owner?.id === me.id || prospect.sdr?.id === me.id),
  );
}

/** Phone, email and LinkedIn (Rakesh, 5 Nov): any rep who sees the prospect, as they find them wrong on a call. Every change is logged. */
export function canEditProspectContact(me: MeRead | undefined, prospect: Owned): boolean {
  return Boolean(me && !me.view_only && (me.is_admin || isRep(me))) || canEditProspect(me, prospect);
}

/** Owner slots: admins on any prospect, AEs and SDRs on the prospects they can edit, the marketing role on marketing leads. */
export function canAssignProspect(me: MeRead | undefined, prospect: Owned): boolean {
  return canEditProspect(me, prospect) && Boolean(me && (me.is_admin || isRep(me) || marketingLead(me, prospect)));
}

/** Deleting: admins, AEs and SDRs on any prospect, the marketing role on marketing leads. */
export function canDeleteProspect(me: MeRead | undefined, prospect: { lead_origin?: string | null }): boolean {
  return Boolean(me && !me.view_only && (me.is_admin || isRep(me) || marketingLead(me, prospect)));
}

/** Find people is gone: prospecting finds them before an account reaches a rep. This stays until the Accounts tab stops importing it. */
export function canFindPeople(_me: MeRead | undefined): boolean {
  return false;
}

/** Asking the Prospecting Agent for more people spends credits: AEs, SDRs and admins. */
export function canAskForContacts(me: MeRead | undefined): boolean {
  return Boolean(me && !me.view_only && (me.is_admin || isRep(me)));
}

/** Calling is team work: any AE, SDR or admin logs calls on any prospect; others only on their own. */
export function canLogCall(me: MeRead | undefined, prospect: Owned): boolean {
  return Boolean(me && !me.view_only && (me.is_admin || isRep(me))) || canEditProspect(me, prospect);
}

/** Spec 51.4: the AE decides, the SDR when there's no AE; admins and anyone reviewing sourcing can too. The server has the last word (a retry's finds are the rep's who ran it). */
export function canReview(me: MeRead | undefined, prospect: Owned): boolean {
  if (!me || me.view_only) return false;
  if (me.is_admin || me.capabilities.includes("review_sales_sourcing") || me.capabilities.includes("review_partner_sourcing")) return true;
  return prospect.owner?.id === me.id || (!prospect.owner && prospect.sdr?.id === me.id);
}
