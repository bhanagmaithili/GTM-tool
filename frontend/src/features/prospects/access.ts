import type { MeRead, PersonRef } from "@/shared/api/generated/model";

type Owned = { owner: PersonRef | null; sdr: PersonRef | null };

const REP_ROLES = new Set(["ae", "sdr"]);

export function isRep(me: MeRead | undefined): boolean {
  return Boolean(me && REP_ROLES.has(me.role));
}

/** The server's rule: the prospect's AE or SDR, or an admin. View-as is read-only. */
export function canEditProspect(me: MeRead | undefined, prospect: Owned): boolean {
  return Boolean(me && !me.impersonated_by && (me.is_admin || prospect.owner?.id === me.id || prospect.sdr?.id === me.id));
}

/** Owner slots: admins on any prospect, AEs and SDRs on the prospects they can edit. */
export function canAssignProspect(me: MeRead | undefined, prospect: Owned): boolean {
  return canEditProspect(me, prospect) && Boolean(me && (me.is_admin || isRep(me)));
}

/** Finding people is rep work and may spend provider credits: AEs, SDRs and admins. */
export function canFindPeople(me: MeRead | undefined): boolean {
  return Boolean(me && !me.impersonated_by && (me.is_admin || isRep(me)));
}

/** Calling is team work: any AE, SDR or admin logs calls on any prospect; others only on their own. */
export function canLogCall(me: MeRead | undefined, prospect: Owned): boolean {
  return Boolean(me && !me.impersonated_by && (me.is_admin || isRep(me))) || canEditProspect(me, prospect);
}
