import type { ProspectingBatch } from "../lib/api";

// Celery states that will not change any more. The status endpoint's
// completed_enrichments counts only SUCCESS, so one failed enrichment kept the
// import page polling every 3 s until the batch expired (24 h).
const FINISHED_STATES = new Set(["success", "failure", "revoked"]);

export function enrichmentProgress(batch: ProspectingBatch): {
  total: number;
  finished: number;
  failed: number;
  done: boolean;
} {
  const tracked = (batch.companies ?? []).filter((company) => company.task_id);
  if (tracked.length === 0) {
    const total = batch.created;
    const finished = Math.min(batch.completed_enrichments ?? 0, total);
    return { total, finished, failed: 0, done: finished >= total };
  }
  const states = tracked.map((company) => (company.status || "").toLowerCase());
  const finished = states.filter((state) => FINISHED_STATES.has(state)).length;
  const failed = states.filter((state) => state === "failure" || state === "revoked").length;
  return { total: tracked.length, finished, failed, done: finished >= tracked.length };
}

// One failed status request is usually a blip (deploy, network); stop only
// after this many in a row.
export const MAX_CONSECUTIVE_POLL_ERRORS = 2;
