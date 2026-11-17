import { useEffect, useState } from "react";

import { useChangeContentSequence } from "@/shared/api/generated/content/content";
import { Button, Field, Textarea, toast } from "@/shared/ui";

interface Props {
  sequenceId: string;
  value: string | null | undefined;
  canEdit: boolean;
  approved: boolean;
  onSaved: () => void;
  /** Tells the sequence page what is typed but not saved, so "Save steps" can save it too. */
  onDraft?: (draft: string | null) => void;
}

/** What the first (theme) task asks for. Empty means the task keeps its usual wording. A change to an approved sequence needs approving again. */
export function ThemeRequest({ sequenceId, value, canEdit, approved, onSaved, onDraft }: Props) {
  const change = useChangeContentSequence();
  const [text, setText] = useState(value ?? "");
  const dirty = text.trim() !== (value ?? "").trim();
  useEffect(() => {
    onDraft?.(dirty ? text.trim() : null);
    return () => onDraft?.(null);
  }, [dirty, text, onDraft]);

  const save = async () => {
    try {
      await change.mutateAsync({ sequenceId, data: { theme_request: text.trim() } });
      toast.success(approved ? "Saved. It needs approving again" : "Theme request saved");
      onSaved();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The theme request wasn't saved");
    }
  };

  if (!canEdit) {
    return (
      <Field label="Theme request">
        <p className="text-sm text-fg-muted">{value?.trim() ? value : "The theme task keeps its usual wording."}</p>
      </Field>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <Field label="Theme request" hint="What the first task asks for. Leave it empty for the usual wording.">
        <Textarea rows={3} maxLength={2000} value={text} onChange={(event) => setText(event.target.value)} placeholder="Pick this week's customer story and the angle" />
      </Field>
      {dirty ? (
        <div className="flex flex-wrap items-center gap-3">
          <Button loading={change.isPending} onClick={() => void save()}>
            Save theme request
          </Button>
          <span className="text-sm text-fg-muted">Not saved yet. Saving the steps saves it too.</span>
        </div>
      ) : null}
    </div>
  );
}
