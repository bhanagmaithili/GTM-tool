import type { User } from "../types";
import { canEditRecord } from "./recordAccess";

type OwnedRecord = Parameters<typeof canEditRecord>[1];

/**
 * Calling is a team activity: any AE, SDR or admin may log a call on any
 * prospect (backend can_log_call / authorize_call_logging, 9896d07). Other
 * roles can still log calls on records they own. Everything else about a
 * prospect stays owner-only — use canEditRecord for that.
 */
export function canLogCall(user: User | null | undefined, record: OwnedRecord): boolean {
  if (!user) return false;
  return ["admin", "superadmin", "ae", "sdr"].includes(user.role) || canEditRecord(user, record);
}
