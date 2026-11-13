import type { ListDesignationsParams } from "@/shared/api/generated/model";

/** What the Designation filter holds: job titles picked one by one, and/or one "has these words" rule. */
export interface DesignationValue {
  titles: string[];
  contains: string;
}

export const blankDesignation: DesignationValue = { titles: [], contains: "" };

export const hasDesignation = (value: DesignationValue) => value.titles.length > 0 || value.contains.trim() !== "";

/** The list endpoints' parameters for it, left out when nothing is picked. */
export function designationParams(value: DesignationValue): { designation?: string[]; designation_contains?: string } {
  return { ...(value.titles.length ? { designation: value.titles } : {}), ...(value.contains.trim() ? { designation_contains: value.contains.trim() } : {}) };
}

export type DesignationScope = Pick<ListDesignationsParams, "sequence_id">;
