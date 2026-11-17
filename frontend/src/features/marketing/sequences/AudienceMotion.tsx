import { useEffect, useState } from "react";

import { useChangeContentSequence } from "@/shared/api/generated/content/content";
import { Button, Field, Input, toast } from "@/shared/ui";

interface Props {
  sequenceId: string;
  persona: string | null | undefined;
  motion: string | null | undefined;
  canEdit: boolean;
  approved: boolean;
  onSaved: () => void;
  /** Tells the sequence page what is typed but not saved, so "Save steps" can save it too. */
  onDraft?: (draft: { persona: string; motion: string } | null) => void;
}

/** Who the content is for and which marketing motion it serves: the Brief agent uses these words instead of its default audience and "unknown". A change to an approved sequence needs approving again. */
export function AudienceMotion({ sequenceId, persona, motion, canEdit, approved, onSaved, onDraft }: Props) {
  const change = useChangeContentSequence();
  const [who, setWho] = useState(persona ?? "");
  const [which, setWhich] = useState(motion ?? "");
  const dirty = who.trim() !== (persona ?? "").trim() || which.trim() !== (motion ?? "").trim();
  useEffect(() => {
    onDraft?.(dirty ? { persona: who.trim(), motion: which.trim() } : null);
    return () => onDraft?.(null);
  }, [dirty, who, which, onDraft]);

  const save = async () => {
    try {
      await change.mutateAsync({ sequenceId, data: { persona: who.trim(), motion: which.trim() } });
      toast.success(approved ? "Saved. It needs approving again" : "Audience and motion saved");
      onSaved();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The audience and motion weren't saved");
    }
  };

  if (!canEdit) {
    return (
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Audience">
          <p className="text-sm text-fg-muted">{persona?.trim() ? persona : "The Brief agent's usual audience."}</p>
        </Field>
        <Field label="Motion">
          <p className="text-sm text-fg-muted">{motion?.trim() ? motion : "Not set."}</p>
        </Field>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Audience" hint="Who the content is for. Empty: the Brief agent's usual audience.">
          <Input maxLength={300} value={who} onChange={(event) => setWho(event.target.value)} placeholder="Head of Implementation at a mid-size SaaS company" />
        </Field>
        <Field label="Motion" hint="The marketing motion letter A to E and who it is for. Empty: unknown.">
          <Input maxLength={120} value={which} onChange={(event) => setWhich(event.target.value)} placeholder="B - SI partner leads" />
        </Field>
      </div>
      {dirty ? (
        <div className="flex flex-wrap items-center gap-3">
          <Button loading={change.isPending} onClick={() => void save()}>
            Save audience and motion
          </Button>
          <span className="text-sm text-fg-muted">Not saved yet. Saving the steps saves it too.</span>
        </div>
      ) : null}
    </div>
  );
}
