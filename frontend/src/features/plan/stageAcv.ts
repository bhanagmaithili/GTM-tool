import type { DealDetail, MeRead } from "@/shared/api/generated/model";

/*
 * A stage whose rules ask for the first-year ACV (Closed Won, by default) records it as the deal moves there:
 * the sales plan measures AEs on it, and once a deal is won only admins and the Head of Sales change it.
 * The same rules as the server's (gtm/modules/plan/credit.py), checked before anything is saved.
 */

export type AcvDeal = Pick<DealDetail, "value" | "first_year_acv" | "owner">;

/** What the person typed: the first-year ACV, and the deal's value when it has none yet. */
export interface AcvDraft {
  acv: string;
  value: string;
}

export interface AcvCheck {
  /** Nothing about the ACV stops the move. */
  ready: boolean;
  /** Why this person can't move the deal there: someone else records its ACV. */
  blocked: string | null;
  /** They may type it in; otherwise the recorded ACV is only shown. */
  editable: boolean;
  /** The deal has no value yet, so the move asks for that too. */
  needsValue: boolean;
  error: string | null;
  /** What to save before the move. */
  write: { value: number | null; firstYearAcv: number } | null;
}

export function startingAcv(deal: AcvDeal): AcvDraft {
  const start = deal.first_year_acv ?? deal.value;
  return { acv: start === null || start === undefined ? "" : String(start), value: "" };
}

/** Admins and the Head of Sales record it any time, the deal's AE while it's open. View-as is read-only. */
export function acvRecorder(me: MeRead | undefined, deal: AcvDeal): { allowed: boolean; manager: boolean } {
  if (!me || me.impersonated_by) return { allowed: false, manager: false };
  const manager = me.is_admin || me.capabilities.includes("manage_plan");
  return { allowed: manager || deal.owner?.id === me.id, manager };
}

/** An amount as typed: null when empty, NaN when it isn't a number of zero or more. */
function amount(text: string): number | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : Number.NaN;
}

export function checkAcv(deal: AcvDeal, recorder: { allowed: boolean; manager: boolean }, draft: AcvDraft): AcvCheck {
  const recorded = deal.first_year_acv ?? null;
  if (!recorder.allowed) {
    const blocked = recorded === null ? "Only the deal's AE, admins and the Head of Sales can record its first-year ACV, which this stage needs. Ask one of them to move it." : null;
    return { ready: recorded !== null, blocked, editable: false, needsValue: false, error: null, write: null };
  }
  const needsValue = deal.value === null || deal.value === undefined;
  const value = needsValue ? amount(draft.value) : (deal.value as number);
  const acv = amount(draft.acv);
  let error: string | null = null;
  if (Number.isNaN(acv) || (value !== null && Number.isNaN(value))) error = "Enter an amount of zero or more.";
  else if (acv !== null && value !== null && acv > value && !recorder.manager) error = "It can't be more than the deal's value.";
  const ready = !error && acv !== null && value !== null;
  return { ready, blocked: null, editable: true, needsValue, error, write: ready && acv !== null ? { value: needsValue ? value : null, firstYearAcv: acv } : null };
}
