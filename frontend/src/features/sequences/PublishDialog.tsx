import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { useState } from "react";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { getGetSequenceDetailQueryKey, getListSequencesQueryKey, usePublishSequence } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { people } from "./labels";
import type { DraftSteps } from "./useDraftSteps";

/** Publishing: the draft becomes the version new people join; anyone already in it keeps the version they started. */
export function PublishDialog({ detail, draft, onClose }: { detail: SequenceDetail; draft: DraftSteps; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const publish = usePublishSequence();
  const problems = draft.problems.flatMap((found, index) => found.map((problem) => `Step ${index + 1}: ${problem}`));
  const inProgress = (detail.people.active ?? 0) + (detail.people.paused ?? 0);
  const next = (detail.version ?? 0) + 1;

  const go = async () => {
    try {
      await draft.flush();
      const saved = await publish.mutateAsync({ sequenceId: detail.id, data: { note: note.trim() || null } });
      queryClient.setQueryData(getGetSequenceDetailQueryKey(detail.id), saved);
      void queryClient.invalidateQueries({ queryKey: getListSequencesQueryKey() });
      toast.success(`Version ${saved.version} is live`, {
        description: detail.version ? `New people join it; ${people(inProgress)} carry on with version ${detail.version}.` : "You can add people now.",
      });
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "It didn't publish");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={detail.version ? `Publish version ${next}?` : "Publish this sequence?"}
      description={
        detail.version
          ? `People added from now on get version ${next}. The ${people(inProgress)} in it now carry on with version ${detail.version}; nothing already sent changes.`
          : `It goes live: ${detail.shared ? "you and the team" : "you"} can add people, and its first steps start in their next sending hours.`
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={publish.isPending} disabled={problems.length > 0 || !draft.steps.length} onClick={() => void go()}>
            Publish
          </Button>
        </>
      }
    >
      {problems.length || !draft.steps.length ? (
        <div className="flex flex-col gap-1.5 rounded-md bg-warning-soft px-3 py-2.5 text-sm">
          <p className="font-medium text-fg">Fix these first:</p>
          <ul className="flex flex-col gap-1">
            {!draft.steps.length ? <li>Add at least one step.</li> : null}
            {problems.map((problem) => (
              <li key={problem} className="flex items-start gap-1.5 text-fg">
                <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warning" /> {problem}
              </li>
            ))}
          </ul>
        </div>
      ) : detail.version ? (
        <Field label="What changed? (optional)" hint="Shown in the version list, so the team knows why there's a new version.">
          <Input value={note} onChange={(event) => setNote(event.target.value)} maxLength={300} placeholder="Shorter second email; added a LinkedIn step" />
        </Field>
      ) : null}
    </Dialog>
  );
}
