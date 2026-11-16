import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListPressTargetsQueryKey, useChangePressTarget, useCreatePressTarget, useListPitchPieces } from "@/shared/api/generated/press-targets/press-targets";
import type { PressTarget, TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { KINDS, STATUSES } from "./targets";

/** Add a target, or change one. Last contact is typed in by hand; the CRM records who typed it. Nothing is sent or drafted from here. */
export function TargetDialog({ target, team, meId, onClose }: { target?: PressTarget; team: TeamMember[] | undefined; meId: string | undefined; onClose: () => void }) {
  const queryClient = useQueryClient();
  const create = useCreatePressTarget();
  const change = useChangePressTarget();
  const pieces = useListPitchPieces({ query: { staleTime: 60_000 } }).data;
  const [name, setName] = useState(target?.name ?? "");
  const [outlet, setOutlet] = useState(target?.outlet ?? "");
  const [kind, setKind] = useState<string>(target?.kind ?? "analyst");
  const [status, setStatus] = useState<string>(target?.status ?? "to_pitch");
  const [owner, setOwner] = useState(target ? (target.owner?.id ?? "") : (meId ?? ""));
  const [contact, setContact] = useState(target?.last_contact_on ?? "");
  const [notes, setNotes] = useState(target?.notes ?? "");
  const [piece, setPiece] = useState(target?.pitch_piece?.id ?? "");
  const [tried, setTried] = useState(false);
  const pending = create.isPending || change.isPending;
  const problem = !name.trim() ? "Say who it is" : !outlet.trim() ? "Say which outlet or firm" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    const data = {
      name: name.trim(), outlet: outlet.trim(), kind: kind as never, status: status as never, notes: notes.trim() || null,
      owner_id: owner || null, last_contact_on: contact || null, content_piece_id: piece || null,
    };
    try {
      if (target) await change.mutateAsync({ targetId: target.id, data });
      else await create.mutateAsync({ data: { ...data, notes: data.notes ?? undefined } });
      toast.success(target ? "Saved" : "Target added");
      void queryClient.invalidateQueries({ queryKey: getListPressTargetsQueryKey() });
      void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).endsWith("/history") && String(query.queryKey[0]).includes("/press-targets/") });
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !pending && onClose()}
      title={target ? "Change this target" : "Add a press or analyst target"}
      description="Who we pitch and where it stands. The CRM sends and drafts nothing."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={pending} onClick={() => void save()}>
            {target ? "Save" : "Add the target"}
          </Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Name (the person)">
            <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Dana Lee" />
          </Field>
          <Field label="Outlet (firm or publication)">
            <Input value={outlet} onChange={(event) => setOutlet(event.target.value)} placeholder="Gartner" />
          </Field>
          <Field label="Kind">
            <Select value={kind} onChange={(event) => setKind(event.target.value)}>
              {KINDS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Status">
            <Select value={status} onChange={(event) => setStatus(event.target.value)}>
              {STATUSES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Owner">
            <Select value={owner} onChange={(event) => setOwner(event.target.value)}>
              <option value="">Nobody yet</option>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.id === meId ? `${person.name} (you)` : person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Last contact" hint="Type it in; we record who set it.">
            <Input type="date" value={contact} onChange={(event) => setContact(event.target.value)} />
          </Field>
        </div>
        <Field label="Pitch piece (optional)" hint="A content piece of kind Pitch. Shown as a link only; its approval stays in Sequences.">
          <Select value={piece} onChange={(event) => setPiece(event.target.value)}>
            <option value="">None</option>
            {pieces?.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Notes">
          <Textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
