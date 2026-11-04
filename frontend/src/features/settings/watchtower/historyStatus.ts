import type { HistoryRunView } from "@/shared/api/generated/model";

const REASONS: Record<string, string> = {
  warning: "LinkedIn showed a warning",
  checkpoint: "LinkedIn asked to check it's you",
  outside_hours: "outside working hours",
  not_own_account: "Watchtower isn't on their own LinkedIn",
  sending_in_progress: "a LinkedIn step was sending",
};

/** Where a rep's import is, in a few words (spec 48.3). */
export function historyStatus(run: HistoryRunView | null | undefined): string {
  if (!run) return "Not requested";
  const test = run.test ? "Test: " : "";
  const reason = run.stop_reason ? REASONS[run.stop_reason] ?? run.stop_reason : "";
  switch (run.status) {
    case "requested":
      return `${test}Requested, waiting for Watchtower`;
    case "running":
      return `${test}Running, ${run.batches_in} of ${run.batches_total ?? "?"}`;
    case "paused":
      return `${test}Paused, ${reason}`;
    case "stopped":
      return `${test}Stopped: ${reason}`;
    default:
      return `${test}Done: ${run.imported} messages from ${run.matched} people; ${run.unmatched} conversations dropped`;
  }
}
