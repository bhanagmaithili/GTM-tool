import { useQueryClient } from "@tanstack/react-query";
import { Check, CloudOff, Loader2 } from "lucide-react";
import { useState } from "react";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { getGetSequenceDetailQueryKey, useDiscardSequenceDraft, useStartSequenceDraft } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, toast } from "@/shared/ui";
import { people } from "./labels";
import type { DraftSteps, SaveState } from "./useDraftSteps";

function Saved({ state }: { state: SaveState }) {
  if (state === "saving" || state === "unsaved") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-fg-muted">
        <Loader2 aria-hidden className="size-3 animate-spin" /> Saving…
      </span>
    );
  }
  if (state === "failed") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-danger">
        <CloudOff aria-hidden className="size-3" /> Not saved
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs text-fg-muted">
      <Check aria-hidden className="size-3" /> Saved
    </span>
  );
}

/** Above the steps: whether you're looking at a draft or the live version, who it affects, and the way to edit or drop it. */
export function DraftBanner({ detail, draft }: { detail: SequenceDetail; draft: DraftSteps }) {
  const queryClient = useQueryClient();
  const [discarding, setDiscarding] = useState(false);
  const store = (saved: SequenceDetail) => queryClient.setQueryData(getGetSequenceDetailQueryKey(detail.id), saved);
  const failed = (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't work");
  const start = useStartSequenceDraft({ mutation: { onSuccess: store, onError: failed } });
  const discard = useDiscardSequenceDraft({
    mutation: {
      onSuccess: (saved) => {
        store(saved);
        setDiscarding(false);
        toast.success("Draft discarded", { description: `The steps are back to version ${saved.version}.` });
      },
      onError: failed,
    },
  });
  const inProgress = (detail.people.active ?? 0) + (detail.people.paused ?? 0);
  const live = detail.version !== null && detail.version !== undefined;
  const row = "flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-line px-4 py-2 text-sm md:px-6";

  if (draft.editing) {
    return (
      <div className={`${row} bg-accent-soft`} role="status">
        <span className="min-w-0 flex-1 text-fg">
          {!live
            ? "Draft: not live yet. Publish it when the steps are ready, then add people."
            : inProgress
              ? `You're editing a draft. The ${people(inProgress)} on version ${detail.version} keep it; people added after you publish get the new one.`
              : `You're editing a draft. Nobody is on version ${detail.version} right now; people added after you publish get the new one.`}
        </span>
        <Saved state={draft.state} />
        {live ? (
          <Button size="xs" variant="ghost" onClick={() => setDiscarding(true)}>
            Discard draft
          </Button>
        ) : null}
        <Dialog
          open={discarding}
          onOpenChange={setDiscarding}
          title="Discard this draft?"
          description={`Your changes since version ${detail.version} are dropped. Nobody was affected by them.`}
          footer={
            <>
              <Button variant="ghost" onClick={() => setDiscarding(false)}>
                Keep editing
              </Button>
              <Button variant="danger" loading={discard.isPending} onClick={() => discard.mutate({ sequenceId: detail.id })}>
                Discard draft
              </Button>
            </>
          }
        >
          {null}
        </Dialog>
      </div>
    );
  }
  if (!detail.can_edit) {
    return (
      <div className={row}>
        <span className="text-fg-muted">
          Only {detail.owner?.name ?? "its owner"} or an admin changes this sequence. Duplicate it (⋯) to make a version of your own.
        </span>
      </div>
    );
  }
  if (detail.status === "archived") {
    return (
      <div className={row}>
        <span className="text-fg-muted">Archived. Restore it (⋯) to edit it or add people again.</span>
      </div>
    );
  }
  return (
    <div className={row}>
      <span className="min-w-0 flex-1 text-fg-muted">
        Version {detail.version} is live{inProgress ? ` with ${people(inProgress)} in it` : ""}. Editing makes a draft; nobody sees it until you publish.
      </span>
      <Button size="xs" loading={start.isPending} onClick={() => start.mutate({ sequenceId: detail.id })}>
        Edit steps
      </Button>
    </div>
  );
}
