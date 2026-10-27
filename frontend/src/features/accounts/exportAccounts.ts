import { exportAccounts } from "@/shared/api/generated/accounts/accounts";
import type { ExportAccountsParams } from "@/shared/api/generated/model";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";

/** The server's CSV of the filtered list (or only the picked accounts), in list order, with each imported file's own columns at the end. */
export async function downloadAccountsCsv(params: ExportAccountsParams, ids: string[] = []) {
  downloadCsv(datedFilename("accounts"), await exportAccounts({ ids }, params));
}
