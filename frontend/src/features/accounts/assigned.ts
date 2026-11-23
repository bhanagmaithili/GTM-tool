/** "Assigned in the last N days": the lists' rolling window, as the URL spells it (the Accounts and Prospects lists share it). */
export const ASSIGNED_WINDOWS = ["7", "30", "90"] as const;
export type AssignedWindow = (typeof ASSIGNED_WINDOWS)[number];

/** The Assigned filter's choices. */
export const ASSIGNED_OPTIONS = [{ value: "", label: "Any time" }, ...ASSIGNED_WINDOWS.map((days) => ({ value: days, label: `Last ${days} days` }))];
