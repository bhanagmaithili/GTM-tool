import { formatRelative } from "@/shared/lib/format";

/** When the team last called, emailed or messaged them, or "Never". */
export const touch = (at: string | null | undefined) => (at ? formatRelative(at) : "Never");
