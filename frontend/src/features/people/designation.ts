/** The Designation filter is the words a job title must have; "" is off. */
export const blankDesignation = "";

export const hasDesignation = (value: string) => value.trim() !== "";

/** The list endpoints' parameter for it, left out when empty. */
export function designationParams(value: string): { designation_contains?: string } {
  return value.trim() ? { designation_contains: value.trim() } : {};
}
