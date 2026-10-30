/** A share as a whole percent, or a dash when there is nothing to divide by. */
export const pct = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${Math.round(value)}%`);
