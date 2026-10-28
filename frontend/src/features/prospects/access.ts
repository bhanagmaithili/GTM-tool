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
    me && !me.impersonated_by && (me.is_admin || marketingLead(me, prospect) || prospect.owner?.id === me.id || prospect.sdr?.id === me.id),
  );
}

/** Owner slots: admins on any prospect, AEs and SDRs on the prospects they can edit, the marketing role on marketing leads. */
export function canAssignProspect(me: MeRead | undefined, prospect: Owned): boolean {
  return canEditProspect(me, prospect) && Boolean(me && (me.is_admin || isRep(me) || marketingLead(me, prospect)));
}

/** Deleting: admins, AEs and SDRs on any prospect, the marketing role on marketing leads. */
export function canDeleteProspect(me: MeRead | undefined, prospect: { lead_origin?: string | null }): boolean {
  return Boolean(me && !me.impersonated_by && (me.is_admin || isRep(me) || marketingLead(me, prospect)));
}

/** Finding people is rep work and may spend provider credits: AEs, SDRs and admins. */
export function canFindPeople(me: MeRead | undefined): boolean {
  return Boolean(me && !me.impersonated_by && (me.is_admin || isRep(me)));
}

/** Calling is team work: any AE, SDR or admin logs calls on any prospect; others only on their own. */
export function canLogCall(me: MeRead | undefined, prospect: Owned): boolean {
  return Boolean(me && !me.impersonated_by && (me.is_admin || isRep(me))) || canEditProspect(me, prospect);
}
