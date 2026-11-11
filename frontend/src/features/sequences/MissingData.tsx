import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useState } from "react";

import {
  getGetMissingDataQueryKey,
  getGetReEnrichQueryKey,
  useGetMissingData,
  useGetReEnrich,
  usePlanReEnrich,
  useStartReEnrich,
} from "@/shared/api/generated/re-enrich/re-enrich";
import { getListSequencePeopleQueryKey } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatNumber } from "@/shared/lib/format";
import { Button, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";

export type Missing = "phone" | "linkedin" | null;

const plural = (n: number, one: string, many: string) => `${formatNumber(n)} ${n === 1 ? one : many}`;

/** How many people in the campaign have no phone or no LinkedIn address (each a filter on the list), and, for admins, Re-enrich. */
export function MissingData({ sequenceId, picked, onPick }: { sequenceId: string; picked: Missing; onPick: (value: Missing) => void }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [again, setAgain] = useState(false);
  const counts = useGetMissingData(sequenceId);
  const progress = useGetReEnrich(sequenceId, { query: { refetchInterval: (query) => (query.state.data?.running ? 15_000 : false) } });
  const plan = usePlanReEnrich();
  const start = useStartReEnrich({
    mutation: {
      onSuccess: (started) => {
        setOpen(false);
        void queryClient.invalidateQueries({ queryKey: getGetReEnrichQueryKey(sequenceId) });
        toast.success(`Looking up ${plural(started.asked, "person", "people")}`, { description: "It runs in the background. The counts here update as results come in." });
      },
      onError: (error: unknown) => toast.error(isApiError(error) ? error.message : "The re-enrich didn't start"),
    },
  });
  const found = counts.data;
  if (!found || (!found.phone && !found.linkedin && !progress.data?.job_id)) return null;
  const state = progress.data;
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: getGetMissingDataQueryKey(sequenceId) });
    void queryClient.invalidateQueries({ queryKey: getListSequencePeopleQueryKey(sequenceId) });
  };
  const pill = (value: "phone" | "linkedin", n: number, label: string) =>
    n || picked === value ? (
      <Button key={value} size="sm" variant={picked === value ? "primary" : "secondary"} aria-pressed={picked === value} onClick={() => onPick(picked === value ? null : value)}>
        {plural(n, "person", "people")} {label}
      </Button>
    ) : null;
  const asked = plan.data;
  return (
    <div className="flex flex-wrap items-center gap-2" data-tour="missing-data">
      {pill("phone", found.phone, "missing a phone")}
      {pill("linkedin", found.linkedin, "missing LinkedIn")}
      {found.can_re_enrich && (found.phone || found.linkedin) ? (
        <Popover
          open={open}
          onOpenChange={(next) => {
            setOpen(next);
            if (next) plan.mutate({ sequenceId, data: { fields: picked ? [picked] : ["phone", "linkedin"], try_again: again } });
          }}
        >
          <PopoverTrigger asChild>
            <Button size="sm" disabled={state?.running}>
              <RefreshCw aria-hidden className="size-3.5" /> {state?.running ? "Re-enriching…" : "Re-enrich"}
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 p-3 text-sm">
            {plan.isPending || !asked ? (
              <p className="text-fg-muted">Working out who can be looked up…</p>
            ) : (
              <>
                <p className="text-fg">
                  Look up {plural(asked.asked, "person", "people")}
                  {picked ? ` missing ${picked === "phone" ? "a phone" : "LinkedIn"}` : " missing a phone or LinkedIn"}. MoltSets first, then Apollo for what is still blank.
                </p>
                <ul className="flex flex-col gap-0.5 text-xs text-fg-muted">
                  <li>{plural(asked.phones, "phone", "phones")} · {plural(asked.linkedins, "LinkedIn address", "LinkedIn addresses")}{asked.emails ? ` · ${plural(asked.emails, "email", "emails")} (blank)` : ""}</li>
                  <li>Apollo: up to {formatNumber(asked.apollo_credits_worst_case)} credits at most (an estimate)</li>
                  {asked.not_asked ? (
                    <li>
                      {plural(asked.not_asked, "person is", "people are")} left out: {Object.entries(asked.not_asked_why ?? {}).map(([why, n]) => `${why.replace(/: not asked$/, "")} (${n})`).join("; ")}
                    </li>
                  ) : null}
                </ul>
                {asked.last_by ? <p className="text-xs text-fg-muted">Last started by {asked.last_by}{asked.last_at ? ` on ${formatDateTime(asked.last_at)}` : ""}.</p> : null}
                <p className="text-xs text-fg-muted">Charges nothing for people left out.</p>
                {asked.skipped?.length ? (
                  <ul className="flex flex-col gap-0.5 text-xs text-fg-muted">
                    {asked.skipped.map((line) => (
                      <li key={line} className="break-words">{line}</li>
                    ))}
                  </ul>
                ) : null}
                {asked.recent || asked.not_found ? (
                  <label className="flex items-center gap-2 text-xs text-fg">
                    <input
                      type="checkbox"
                      checked={again}
                      onChange={(event) => {
                        setAgain(event.target.checked);
                        plan.mutate({ sequenceId, data: { fields: picked ? [picked] : ["phone", "linkedin"], try_again: event.target.checked } });
                      }}
                    />
                    Try again anyway (asks the providers again, and spends credits)
                  </label>
                ) : null}
                {!asked.apollo_on ? <p className="text-xs text-danger">Apollo is switched off in Settings, so this can't run yet.</p> : null}
                {!asked.studio_ready ? <p className="text-xs text-danger">The prospecting workflow isn't ready right now.</p> : null}
                <Button
                  size="sm"
                  variant="primary"
                  disabled={!asked.asked || !asked.apollo_on || !asked.studio_ready || start.isPending}
                  onClick={() => start.mutate({ sequenceId, data: { fields: picked ? [picked] : ["phone", "linkedin"], try_again: again } }, { onSettled: refresh })}
                >
                  Look up {asked.asked}
                </Button>
              </>
            )}
          </PopoverContent>
        </Popover>
      ) : null}
      {state?.job_id ? (
        <span className="text-xs text-fg-muted" role="status">
          {state.running ? `Re-enrich running (${state.batches_done} of ${state.batches} batches)` : state.stopped ?? "Re-enrich finished"}: found {state.phone_found} phones and {state.linkedin_found} LinkedIn addresses; {state.phone_missing} phones and {state.linkedin_missing} LinkedIn still missing{state.tried_not_found ? ` (${state.tried_not_found} tried, not found)` : ""}. Started by {state.started_by}.
        </span>
      ) : null}
    </div>
  );
}
