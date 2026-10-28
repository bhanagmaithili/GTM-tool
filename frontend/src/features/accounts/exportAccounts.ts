import { exportAccounts } from "@/shared/api/generated/accounts/accounts";
import type { ExportAccountsParams } from "@/shared/api/generated/model";
import { datedFilename, downloadBlob } from "@/shared/lib/csv";

/** The server's CSV of the filtered list (or only the picked accounts), in list order, with each imported file's own columns at the end. */
export async function downloadAccountsCsv(params: ExportAccountsParams, ids: string[] = []) {
  // The server checked "Export lists" and logged the export when it made the file; downloadCsv would log it again.
  const csv = await exportAccounts({ ids }, params);
  downloadBlob(datedFilename("accounts"), new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
}
