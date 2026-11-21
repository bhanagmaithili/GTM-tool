import type { ConnectionRow } from "@/shared/api/generated/model";

export const KINDS = [
  { value: "source", label: "Research sources" },
  { value: "destination", label: "Destinations" },
  { value: "ads", label: "Ad platforms" },
] as const;

export const STATUSES = [
  { value: "connected", label: "Connected", tone: "success" },
  { value: "needs_sign_in", label: "Needs sign-in", tone: "warning" },
  { value: "not_connected", label: "Not connected", tone: "neutral" },
] as const;

export const statusOf = (value: string) => STATUSES.find((s) => s.value === value) ?? { value, label: value, tone: "neutral" as const };

/** Rows of one kind (or every kind), optionally of one status, in the order the server sent them. */
export function visible(rows: ConnectionRow[], kind: string, status: string): ConnectionRow[] {
  return rows.filter((r) => (kind === "all" || r.kind === kind) && (status === "all" || r.status === status));
}
