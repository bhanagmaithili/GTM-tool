import type { Attached, TriageRow } from "@/shared/api/generated/model";
import { assignSignalTriage, attachSignalTriage } from "@/shared/api/generated/watchtower/watchtower";
import { isApiError } from "@/shared/api/http";
import { addAccount } from "@/shared/api/legacyAccounts";

/** A company that isn't in the CRM is added the usual way first (Account Sourcing's manual add, with its duplicate checks), then the step runs again. */
async function onceItsAnAccount(row: TriageRow, step: () => Promise<Attached>): Promise<Attached> {
  try {
    return await step();
  } catch (error) {
    if (!isApiError(error) || error.status !== 404) throw error;
  }
  await addAccount({ name: row.company_name || row.domain || "Unnamed company", domain: row.domain ?? null });
  return step();
}

/**
 * Annie's Add as account on a new account candidate. A company already in the CRM just takes the signal. One that isn't is added first.
 * One marked do not target is refused by the server.
 */
export function addAsAccount(row: TriageRow): Promise<Attached> {
  return onceItsAnAccount(row, () => attachSignalTriage(row.id));
}

/**
 * Assign on a waiting signal: the account's AE and SDR, the suggested ones picked to start with. The company is added first if we don't have it.
 * The server writes the owners within a minute, as the Account Backlog's are (prospects follow, the reps are told), and sends them the signal.
 */
export function assignSignal(row: TriageRow, aeId: string, sdrId: string): Promise<Attached> {
  return onceItsAnAccount(row, () => assignSignalTriage(row.id, { ae_id: aeId || null, sdr_id: sdrId || null }));
}
