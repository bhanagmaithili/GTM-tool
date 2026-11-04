import { useMutation, useQueryClient } from "@tanstack/react-query";

import { allowProspectingRetry, askForMoreContacts, getGetProspectingRetryQueryKey, useGetProspectingRetry } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, toast } from "@/shared/ui";

interface Props {
  account: { id: string; name: string };
  /** The account's AE and SDR: an admin can allow either one more retry. */
  owners?: { id: string; name: string }[];
  /** Said first, when the rep should think twice. */
  note?: string;
  onClose: () => void;
}

/** Retry prospecting (spec 51.3): the Prospecting Agent looks once more. It spends credits, so it asks first, and it's one retry per account per rep unless an admin allows another. */
export function AskForContacts({ account, owners = [], note, onClose }: Props) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const retry = useGetProspectingRetry(account.id);
  const ask = useMutation({
    mutationFn: () => askForMoreContacts(account.id),
    onSuccess: (result) => {
      toast.success(result.detail);
      void queryClient.invalidateQueries({
        queryKey: getGetProspectingRetryQueryKey(account.id),
      });
      onClose();
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't start the retry"),
  });
  const allow = useMutation({
    mutationFn: (person: { id: string; name: string }) => allowProspectingRetry(account.id, { user_id: person.id }),
    onSuccess: (_result, person) => toast.success(`${person.name} can retry once more on ${account.name}`),
    onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
  });
  const state = retry.data;
  const others = owners.filter((person) => person.id !== me?.id);

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !ask.isPending && onClose()}
      title={`Retry prospecting at ${account.name}?`}
      description="The Prospecting Agent searches again, passing in everyone already here and anyone rejected, so only new people come back. This uses MoltSets credits, and the credit budgets apply."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={ask.isPending} disabled={!state?.may} onClick={() => ask.mutate()}>
            Retry prospecting
          </Button>
        </>
      }
    >
      {note ? <p className="mb-2 text-sm font-medium text-fg">{note}</p> : null}
      {state && !state.may && state.reason ? <p className="mb-2 text-sm font-medium text-fg">{state.reason}</p> : null}
      <p className="text-sm text-fg-muted">
        It starts within a minute. What it finds waits for your review, whatever their role; nobody is contacted until you approve them.
        {state && !me?.is_admin ? ` You've used ${state.used} of ${state.allowed} ${state.allowed === 1 ? "retry" : "retries"} on this account.` : ""}
      </p>
      {me?.is_admin && others.length ? (
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line-subtle pt-3 text-sm">
          <span className="text-fg-muted">Allow one more retry for</span>
          {others.map((person) => (
            <Button key={person.id} size="sm" loading={allow.isPending && allow.variables?.id === person.id} onClick={() => allow.mutate(person)}>
              {person.name}
            </Button>
          ))}
        </div>
      ) : null}
    </Dialog>
  );
}
