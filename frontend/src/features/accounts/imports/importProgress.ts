import type { ImportBatch } from "@/shared/api/legacyAccounts";

/** Where an import is, in the words its card uses. */
export type ImportState = "running" | "done" | "failed" | "kept";

// Saving takes seconds now and every row updates the import, so one still "running" after this long died part-way.
const STUCK_AFTER_MS = 60 * 60_000;

export function importState(batch: Pick<ImportBatch, "status" | "updated_at">, now: number = Date.now()): ImportState {
  switch (batch.status) {
    // Files that were waiting for a go-ahead to research: there's no research now, and their accounts are saved.
    case "awaiting_confirmation":
    case "cancelled":
      return "kept";
    case "failed":
      return "failed";
    case "completed":
      return "done";
    default:
      return now - new Date(batch.updated_at).getTime() > STUCK_AFTER_MS ? "failed" : "running";
  }
}

export function importPercent(batch: Pick<ImportBatch, "processed_rows" | "total_rows">): number {
  if (!batch.total_rows) return 0;
  return Math.min(100, Math.round((batch.processed_rows / batch.total_rows) * 100));
}

export function etaText(seconds: number | null | undefined): string | null {
  if (!seconds || seconds <= 0) return null;
  if (seconds < 60) return "under a minute left";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `about ${minutes} min left`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return `about ${hours} h${rest ? ` ${rest} min` : ""} left`;
}

/** The rows that failed, as "name: why", whatever shape the server logged them in. */
export function importErrors(errorLog: unknown): string[] {
  if (!Array.isArray(errorLog)) return [];
  return errorLog
    .map((entry) => {
      if (typeof entry === "string") return entry;
      if (entry && typeof entry === "object") {
        const { name, error } = entry as { name?: unknown; error?: unknown };
        const why = typeof error === "string" ? error : "";
        return typeof name === "string" && name ? (why ? `${name}: ${why}` : name) : why;
      }
      return "";
    })
    .filter(Boolean);
}

/** The columns an import reads; Classification is the TAL verdict (Target, Watch or Non-Target). */
export const TEMPLATE_COLUMNS = ["Company Name", "Domain", "Industry", "Employees", "Headquarters", "Region", "Funding Stage", "Classification"];

export function fileSlug(filename: string) {
  return filename.replace(/\.(csv|xlsx)$/i, "").replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase() || "import";
}
