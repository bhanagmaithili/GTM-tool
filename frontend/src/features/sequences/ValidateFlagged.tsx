import { useQueryClient } from "@tanstack/react-query";
import { MailCheck } from "lucide-react";
import { useState } from "react";

import { getGetFlaggedEmailsQueryKey, useCheckFlaggedEmails, useGetFlaggedEmails } from "@/shared/api/generated/email-check/email-check";
import { isApiError } from "@/shared/api/http";
import { useCanLookUp } from "@/shared/session/canLookUp";
import { Button, Popover, PopoverContent, PopoverTrigger, Spinner, toast } from "@/shared/ui";

const PROGRESS_MS = 5000;

/** Validate flagged emails, for admins: everyone whose address looks wrong, with no limit. They go in batches of 50 behind the scenes, and results land on each person's card. A rep sees the progress of a check an admin started, and no button. */
export function ValidateFlagged({ sequenceId }: { sequenceId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const canLookUp = useCanLookUp();
  const flagged = useGetFlaggedEmails(sequenceId, { query: { refetchInterval: (query) => (query.state.data?.checking ? PROGRESS_MS : false) } });
  const check = useCheckFlaggedEmails({
    mutation: {
      onSuccess: (started) => {
        setOpen(false);
        void queryClient.invalidateQueries({ queryKey: getGetFlaggedEmailsQueryKey(sequenceId) });
        const waiting = started.waiting_for_ai ? ` ${started.waiting_for_ai} left out for now: the AI check of their email domain hasn't answered yet and may clear the flag.` : "";
        toast.success(`Checking ${started.started}`, { description: (started.batches > 1 ? "They go 50 at a time, a few minutes apart. Results show on each person's card." : "Results show on each person's card.") + waiting });
      },
      onError: (error: unknown) => toast.error(isApiError(error) ? error.message : "The checks didn't start"),
    },
  });
  const found = flagged.data;
  if (found?.checking) {
    return (
      <p role="status" className="flex items-center gap-1.5 text-sm text-fg-muted">
        <Spinner className="size-3.5" /> Checked {found.checked} of {found.of} flagged emails
      </p>
    );
  }
  if (!found?.total || !canLookUp) return null;
  const more = found.total - found.people.length;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm">
          <MailCheck aria-hidden className="size-3.5" /> Validate flagged emails ({found.total})
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 p-3 text-sm">
        <p className="text-fg">These addresses look wrong. Each check is one MoltSets lookup, so this is {found.total} lookups.</p>
        <ul className="flex max-h-48 flex-col gap-1.5 overflow-y-auto text-xs">
          {found.people.map((person) => (
            <li key={person.id} className="break-words">
              <span className="font-medium text-fg">{person.name}</span> <span className="text-fg-muted">{person.reason}</span>
            </li>
          ))}
          {more > 0 ? <li className="text-fg-muted">and {more} more</li> : null}
        </ul>
        <Button size="sm" variant="primary" disabled={check.isPending} onClick={() => check.mutate({ sequenceId })}>
          Check all {found.total}
        </Button>
      </PopoverContent>
    </Popover>
  );
}
