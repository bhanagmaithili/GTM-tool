import type { IndexStatus } from "../../lib/api";

/**
 * Should the Knowledge Source panel kick off a background Drive sync for a
 * scope? Only when the folder actually changed while the panel is open (the
 * user just picked one), or when the server has never indexed anything for
 * this scope. The old guard lived in a per-mount ref, so every visit to
 * Settings re-scanned the whole folder — twice for admins.
 *
 * `previous` is the folder id this mount saw last (undefined = first look).
 */
export function shouldAutoIndex(
  previous: string | null | undefined,
  current: string | null,
  status: IndexStatus | null,
): boolean {
  if (!current || previous === current) return false;
  if (previous !== undefined) return true;
  // The status was fetched for a different folder (picked while it loaded),
  // so its indexed files say nothing about this one.
  if (status?.folder_id && status.folder_id !== current) return true;
  const everIndexed = Boolean(status && (status.total_files > 0 || status.files.some((file) => file.last_indexed_at)));
  return !everIndexed;
}
