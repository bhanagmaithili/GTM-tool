import { useState } from "react";

import { useChangeContentSequence } from "@/shared/api/generated/content/content";
import type { ContentSequenceDetail, TeamMember } from "@/shared/api/generated/model";
import { Button, Field, Select, toast } from "@/shared/ui";

interface Props {
  sequence: ContentSequenceDetail;
  team: TeamMember[] | undefined;
  onSaved: () => void;
}

/** Who owns the sequence: the person its tasks fall to when a step names nobody. A sequence made from a template starts with whoever made it; its owner, its creator or an admin can change it. An owner can't approve their own sequence. */
export function OwnerPicker({ sequence, team, onSaved }: Props) {
  const change = useChangeContentSequence();
  const current = sequence.owner?.id ?? "";
  const [value, setValue] = useState(current);
  const dirty = value !== "" && value !== current;
  const approved = sequence.status === "approved";

  const save = async () => {
    try {
      await change.mutateAsync({ sequenceId: sequence.id, data: { owner_id: value } });
      toast.success(approved ? "Owner changed. It needs approving again" : "Owner changed");
      onSaved();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The owner wasn't changed");
    }
  };

  if (!sequence.can_edit) return null;
  return (
    <section aria-label="Owner" className="flex flex-col gap-2">
      <Field label="Owner" hint="Their tasks are the ones a step with nobody named falls to.">
        <Select className="w-full" value={value} onChange={(event) => setValue(event.target.value)}>
          {!current ? <option value="">Pick someone</option> : null}
          {team?.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </Select>
      </Field>
      {dirty ? (
        <div>
          <Button loading={change.isPending} onClick={() => void save()}>
            Save owner
          </Button>
        </div>
      ) : null}
    </section>
  );
}
