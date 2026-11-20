import { useState } from "react";

import { useChangeContentSequence } from "@/shared/api/generated/content/content";
import type { ContentSequenceDetail, TeamMember } from "@/shared/api/generated/model";
import { Button, Field, toast } from "@/shared/ui";
import { ApproverSelect } from "./ApproverSelect";
import { APPROVER_ROLES, approverPart, approverValue } from "./sequences";

interface Props {
  sequence: ContentSequenceDetail;
  team: TeamMember[] | undefined;
  onSaved: () => void;
}

const roleWords = (role: string | null | undefined) => APPROVER_ROLES.find((r) => r.value === role)?.label.toLowerCase();
const who = (name: string | undefined, role: string | null | undefined) => (name ? `${name}${role ? ` (${roleWords(role)})` : ""}` : role ? `${roleWords(role)} (nobody named yet)` : "not set");

/** Who approves the sequence, and the optional second approver who goes after them. Changing them on an approved sequence needs approving again. */
export function Approvers({ sequence, team, onSaved }: Props) {
  const change = useChangeContentSequence();
  const first = approverValue(sequence.approver?.id, sequence.approver_role);
  const second = approverValue(sequence.second_approver?.id, sequence.second_approver_role);
  const [a, setA] = useState(first);
  const [b, setB] = useState(second);
  const dirty = a !== first || b !== second;
  const approved = sequence.status === "approved";

  const save = async () => {
    const one = approverPart(a);
    const two = approverPart(b);
    try {
      await change.mutateAsync({
        sequenceId: sequence.id,
        data: { approver_id: one.id, approver_role: one.role, second_approver_id: two.id, second_approver_role: two.role },
      });
      toast.success(approved ? "Saved. It needs approving again" : "Approvers saved");
      onSaved();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The approvers weren't saved");
    }
  };

  if (!sequence.can_edit) {
    return (
      <div className="flex flex-col gap-1 text-sm text-fg-muted">
        <span>Approver {who(sequence.approver?.name, sequence.approver_role)}</span>
        {sequence.second_approver || sequence.second_approver_role ? <span>Then {who(sequence.second_approver?.name, sequence.second_approver_role)}</span> : null}
      </div>
    );
  }
  return (
    <section aria-label="Approvers" className="flex flex-col gap-2">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Approved by" hint="Approves the sequence to run. A role is whoever holds it when you send it for approval. Each piece is approved by the chain in Review & send > Approval settings, which the Sequences page shows.">
          <ApproverSelect value={a} onChange={setA} team={team} empty="Pick someone" />
        </Field>
        <Field label="Then approved by (optional)" hint="A second approval, after the first.">
          <ApproverSelect value={b} onChange={setB} team={team} empty="No second approver" />
        </Field>
      </div>
      {sequence.status === "awaiting_approval" && sequence.second_approver ? (
        <p className="text-sm text-fg-muted">{sequence.approval_stage === 1 ? `Waiting for ${sequence.second_approver.name}, the second approver.` : `Waiting for ${sequence.approver?.name ?? "the approver"}, then ${sequence.second_approver.name}.`}</p>
      ) : null}
      {dirty ? (
        <div>
          <Button loading={change.isPending} disabled={!a} onClick={() => void save()}>
            Save approvers
          </Button>
        </div>
      ) : null}
    </section>
  );
}
