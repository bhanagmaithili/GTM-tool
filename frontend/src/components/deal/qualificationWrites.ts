import type { DealQualification, MeddpiccFieldDetail } from "../../types";

/**
 * MEDDPICC writes from the deal drawer.
 *
 * The drawer used to PUT the whole `qualification` object rebuilt from the
 * `deal` prop it was rendered with. That prop goes stale (board refreshes do
 * not update an open drawer, and two quick edits both start from the same
 * snapshot), and the backend replaced the JSON wholesale — so a level change
 * followed by a notes blur, or an edit racing autofill or a close reason,
 * silently wiped the other write.
 *
 * Each builder below starts from the freshest copy of the deal the drawer
 * knows (the last write's response), changes one dimension, and returns only
 * the top-level qualification key it touched — the server merges keys. They
 * return null when nothing changed, so a blur without an edit sends nothing.
 * The drawer runs them through a per-deal serial queue (see
 * createSerialQueue) so each one is built after the previous write landed.
 */

// The server applies these as a JSON merge patch (RFC 7386): nested objects
// merge key by key, so a key that is simply left out keeps its stored value.
// Clearing a field therefore has to send an explicit null.
type DetailPatch = Omit<MeddpiccFieldDetail, "notes"> & { notes?: string | null };
type QualificationPatch = {
  meddpicc?: DealQualification["meddpicc"];
  meddpicc_details?: Record<string, DetailPatch>;
};

export function meddpiccLevelPatch(
  current: DealQualification | null | undefined,
  key: string,
  level: number,
): QualificationPatch | null {
  const meddpicc = { ...(current?.meddpicc ?? {}) };
  if ((meddpicc[key] ?? 0) === level) return null;
  meddpicc[key] = level;
  return { meddpicc };
}

export function meddpiccNotesPatch(
  current: DealQualification | null | undefined,
  key: string,
  notes: string,
  now: string = new Date().toISOString(),
): QualificationPatch | null {
  const details: Record<string, DetailPatch> = { ...(current?.meddpicc_details ?? {}) };
  const trimmed = notes.trim();
  if ((details[key]?.notes ?? "").trim() === trimmed) return null;
  details[key] = { ...(details[key] ?? {}), notes: trimmed || null, updated_at: now };
  return { meddpicc_details: details };
}

/**
 * Run async tasks one at a time, in the order they were queued. A task that
 * fails does not stop the ones after it.
 */
export function createSerialQueue() {
  let tail: Promise<unknown> = Promise.resolve();
  return function enqueue<T>(task: () => Promise<T>): Promise<T> {
    const run = tail.then(task, task);
    tail = run.catch(() => undefined);
    return run;
  };
}
