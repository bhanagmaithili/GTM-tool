import type { Attached, TriageRow } from "@/shared/api/generated/model";
import { attachSignalTriage } from "@/shared/api/generated/watchtower/watchtower";
import { isApiError } from "@/shared/api/http";
import { addAccount } from "@/shared/api/legacyAccounts";

/**
 * Annie's Add as account on a new account candidate. A company already in the CRM just takes the signal. One that isn't is added the usual
 * way first (Account Sourcing's manual add, with its duplicate checks), and then takes it. One marked do not target is refused by the server.
 */
export async function addAsAccount(row: TriageRow): Promise<Attached> {
  try {
    return await attachSignalTriage(row.id);
  } catch (error) {
    if (!isApiError(error) || error.status !== 404) throw error;
  }
  await addAccount({ name: row.company_name || row.domain || "Unnamed company", domain: row.domain ?? null });
  return attachSignalTriage(row.id);
}
