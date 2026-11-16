import { useState } from "react";

import { useCreateExpansionMilestone, useListExpansionCustomers } from "@/shared/api/generated/expansion/expansion";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { KINDS } from "./expansion";

type Kind = (typeof KINDS)[number]["value"];

/** Record a go-live, a milestone or a renewal on a customer. A go-live also raises a play card. Nothing is sent from here. */
export function NewMilestoneDialog({ onClose, onMade }: { onClose: () => void; onMade: () => void }) {
  const create = useCreateExpansionMilestone();
  const [query, setQuery] = useState("");
  const customers = useListExpansionCustomers({ q: query });
  const [account, setAccount] = useState("");
  const [kind, setKind] = useState<Kind>("go_live");
  const [title, setTitle] = useState("");
  const [happened, setHappened] = useState("");
  const [due, setDue] = useState("");
  const [notes, setNotes] = useState("");
  const [tried, setTried] = useState(false);
  const problem = !account ? "Pick the customer" : !title.trim() ? "Give it a title" : kind === "renewal" && !due ? "A renewal needs its date" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      await create.mutateAsync({ data: { account_id: account, kind, title: title.trim(), ...(happened ? { happened_on: happened } : {}), ...(due ? { due_on: due } : {}), ...(notes.trim() ? { notes: notes.trim() } : {}) } });
      toast.success(kind === "go_live" ? "Go-live recorded, play card raised" : "Recorded");
      onMade();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="Add a milestone"
      description="Record it on a customer. A go-live also raises a play card to accept or decline. The CRM sends nothing."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={() => void save()}>
            Save
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <Field label="Find a customer">
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search customers by name" />
        </Field>
        <Field label="Customer">
          <Select value={account} onChange={(event) => setAccount(event.target.value)}>
            <option value="">Pick a customer</option>
            {customers.data?.map((customer) => (
              <option key={customer.id} value={customer.id}>
                {customer.name}
              </option>
            ))}
          </Select>
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="What happened">
            <Select value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
              {KINDS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Title">
            <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Encore went live" />
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Happened on (optional)">
            <Input type="date" value={happened} onChange={(event) => setHappened(event.target.value)} />
          </Field>
          <Field label={kind === "renewal" ? "Renewal date" : "Due on (optional)"}>
            <Input type="date" value={due} onChange={(event) => setDue(event.target.value)} />
          </Field>
        </div>
        <Field label="Notes (optional)">
          <Textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
