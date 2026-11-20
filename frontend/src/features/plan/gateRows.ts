import type { Measure } from "@/shared/api/generated/model";

/** The rows holding a gate back: tracked, with a target, under the gate line. Said beside the badge so nobody has to work out which row it is. */
export function rowsBelowGate(measures: Measure[], line: number): string {
  return measures
    .filter((m) => m.tracked && m.target && m.percent !== null && m.percent !== undefined && m.percent < line)
    .map((m) => `${m.label.replace(/\s*\(.*\)$/, "")} ${Math.round(m.percent ?? 0)}%`)
    .join(", ");
}
