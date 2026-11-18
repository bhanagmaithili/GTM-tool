import { useState } from "react";

import { getGetContentSequenceSettingsQueryKey, usePutContentSequenceSettings } from "@/shared/api/generated/content/content";
import { Button, Dialog, Switch, toast } from "@/shared/ui";
import { useQueryClient } from "@tanstack/react-query";

/** Admin switch: show a page, article or comparison page draft as a preview with a plain editor in Review & send. Off by default. Turning it on asks first; it only changes how a draft is shown, nothing is posted or sent. */
export function ReadableDraftsSwitch({ on }: { on: boolean }) {
  const [asking, setAsking] = useState(false);
  const save = usePutContentSequenceSettings();
  const queryClient = useQueryClient();
  const turn = async (next: boolean) => {
    try {
      await save.mutateAsync({ data: { readable_drafts_on: next } });
      await queryClient.invalidateQueries({ queryKey: getGetContentSequenceSettingsQueryKey() });
      toast.success(`Readable drafts is ${next ? "on" : "off"}`);
      setAsking(false);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="space-y-1">
        <p className="text-sm font-medium">Readable drafts</p>
        <p className="text-sm text-fg-muted">
          Show page drafts as a preview with a plain editor. Page, article and comparison page drafts open as a read-through (headline, answer, sections, questions) with an Edit tab of plain fields. Off: the draft shows as before. Nothing is posted or sent.
        </p>
      </div>
      <Switch label="Readable drafts" checked={on} disabled={save.isPending} onChange={(next) => (next ? setAsking(true) : void turn(false))} />
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title="Turn on readable drafts?"
          description="Page, article and comparison page drafts will open as a preview with an Edit tab of plain fields for everyone who reviews them."
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" disabled={save.isPending} onClick={() => void turn(true)}>
                Turn it on
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">It only changes how a draft is shown. Nothing is posted or sent.</p>
        </Dialog>
      ) : null}
    </div>
  );
}
