import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListPePartnersQueryKey, useChangePePartner, useCreatePePartner } from "@/shared/api/generated/pe-partners/pe-partners";
import type { PePartner, TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";

export const STATUSES = [
  { value: "active", label: "Active" },
  { value: "paused", label: "Paused" },
  { value: "ended", label: "Ended" },
] as const;

/** Add an operating partner, or change one. The owner starts empty: a person is named, never guessed. */
export function PartnerDialog({ partner, team, onClose }: { partner?: PePartner; team: TeamMember[] | undefined; onClose: () => void }) {
  const queryClient = useQueryClient();
  const create = useCreatePePartner();
  const change = useChangePePartner();
  const [firm, setFirm] = useState(partner?.firm ?? "");
  const [name, setName] = useState(partner?.name ?? "");
  const [status, setStatus] = useState<string>(partner?.status ?? "active");
  const [owner, setOwner] = useState(partner?.owner?.id ?? "");
  const [notes, setNotes] = useState(partner?.notes ?? "");
  const [tried, setTried] = useState(false);
  const problem = !firm.trim() ? "Give the firm" : !name.trim() ? "Give the partner's name" : null;
  const pending = create.isPending || change.isPending;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      const fields = { firm: firm.trim(), name: name.trim(), status: status as never, owner_id: owner || null, notes: notes.trim() || null };
      if (partner) await change.mutateAsync({ partnerId: partner.id, data: fields });
      else await create.mutateAsync({ data: fields });
      toast.success(partner ? "Saved" : "Partner added");
      void queryClient.invalidateQueries({ queryKey: getListPePartnersQueryKey() });
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !pending && onClose()}
      title={partner ? "Change this partner" : "Add an operating partner"}
      description="An operating partner at a private-equity firm we keep warm. A person adds and updates every row; nothing is sent from here."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={pending} onClick={() => void save()}>
            {partner ? "Save" : "Add the partner"}
          </Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <Field label="Firm">
          <Input value={firm} onChange={(event) => setFirm(event.target.value)} autoFocus />
        </Field>
        <Field label="Operating partner">
          <Input value={name} onChange={(event) => setName(event.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Status">
            <Select value={status} onChange={(event) => setStatus(event.target.value)}>
              {STATUSES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Owner">
            <Select value={owner} onChange={(event) => setOwner(event.target.value)}>
              <option value="">Nobody yet</option>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Notes (optional)">
          <Textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
