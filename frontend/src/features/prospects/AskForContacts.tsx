import { useMutation } from "@tanstack/react-query";

import { askForMoreContacts } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, toast } from "@/shared/ui";

interface Props {
  account: { id: string; name: string };
  /** Said first, when the rep should think twice. */
  note?: string;
  onClose: () => void;
}

/** Ask the Prospecting Agent for more people at an account. It spends credits, so it asks first. */
export function AskForContacts({ account, note, onClose }: Props) {
  const ask = useMutation({
    mutationFn: () => askForMoreContacts(account.id),
    onSuccess: (result) => {
      toast.success(result.detail);
      onClose();
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't ask for more contacts"),
  });

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !ask.isPending && onClose()}
      title={`Ask for more contacts at ${account.name}?`}
      description="The Prospecting Agent searches again and leaves out the people already here. This uses data credits."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={ask.isPending} onClick={() => ask.mutate()}>
            Ask for more contacts
          </Button>
        </>
      }
    >
      {note ? <p className="mb-2 text-sm font-medium text-fg">{note}</p> : null}
      <p className="text-sm text-fg-muted">It starts within a minute. People who fit a core role come back ready; anyone else waits for review. Nobody is contacted until a rep approves it.</p>
    </Dialog>
  );
}
