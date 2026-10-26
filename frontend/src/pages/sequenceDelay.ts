// delay_minutes is always the normalized-to-minutes value on the wire; the
// amount + unit fields in the sequence builder are purely a friendlier input
// for it.
export type DelayUnit = "days" | "hours" | "minutes";
export const UNIT_MINUTES: Record<DelayUnit, number> = { days: 1440, hours: 60, minutes: 1 };

// Pick the largest unit that divides the stored value evenly so editing an
// existing "3 days" step shows "3" + "Days", not "4320" + "Min". Only used to
// choose the initial unit for a loaded step.
export function unitAndAmountFromMinutes(total: number): { unit: DelayUnit; amount: number } {
  if (total !== 0 && total % 1440 === 0) return { unit: "days", amount: total / 1440 };
  if (total !== 0 && total % 60 === 0) return { unit: "hours", amount: total / 60 };
  return { unit: "minutes", amount: total };
}

// The amount shown next to the unit picker. It must be in the unit the picker
// shows: deriving it from the minutes alone displayed 600 "Min" as 10, so the
// next keystroke turned 600 minutes into 10.
export function delayAmount(minutes: number, unit: DelayUnit): number {
  return minutes / UNIT_MINUTES[unit];
}

export function delayMinutes(amount: number, unit: DelayUnit): number {
  if (!Number.isFinite(amount)) return 0;
  return Math.round(Math.max(0, amount) * UNIT_MINUTES[unit]);
}
