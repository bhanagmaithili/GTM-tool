import type { Attached, TriageRow } from "@/shared/api/generated/model";
import { attachSignalTriage } from "@/shared/api/generated/watchtower/watchtower";
import { isApiError } from "@/shared/api/http";
import { assignAccount } from "@/shared/api/legacy";
import { addAccount } from "@/shared/api/legacyAccounts";

/**
 * Annie's Add as account on a new account candidate. A company already in the CRM just takes the signal. One that isn't is added the usual
 * way first (Account Sourcing's manual add, with its duplicate checks), and then takes it. One marked do not target is refused by the server.
 */
export async function addAsAccount(row: TriageRow, step: "add" | "place" = "add"): Promise<Attached> {
  try {
    return await attachSignalTriage(row.id, { step });
  } catch (error) {
    if (!isApiError(error) || error.status !== 404) throw error;
  }
  await addAccount({ name: row.company_name || row.domain || "Unnamed company", domain: row.domain ?? null });
  return attachSignalTriage(row.id, { step });
}

/**
 * Assign on a waiting signal: the account's AE and SDR, the suggested ones picked to start with. The signal goes onto its account first,
 * the company added as Add as account does if we don't have it. The owners are written the usual way (with the account's prospects),
 * then the signal goes to them and onto the Assigned list.
 */
export async function assignSignal(row: TriageRow, aeId: string, sdrId: string): Promise<string> {
  const accountId = row.company_id ?? (await addAsAccount(row, "place")).account_id;
  if (aeId) await assignAccount(accountId, "ae", aeId);
  if (sdrId) await assignAccount(accountId, "sdr", sdrId);
  await attachSignalTriage(row.id, { step: "assign" });
  return accountId;
}
