import { useState } from "react";

import { useCreateAdvocacyAsk, useGetAskEligibility, useListCustomerAccounts } from "@/shared/api/generated/advocacy/advocacy";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { KINDS } from "./asks";

type Kind = (typeof KINDS)[number]["value"];

/** Log an ask you made to a customer. The server refuses a second ask inside the cool-down, and says from when it is allowed. Nothing is sent from here. */
export function NewAskDialog({ onClose, onMade }: { onClose: () => void; onMade: () => void }) {
  const create = useCreateAdvocacyAsk();
  const [query, setQuery] = useState("");
  const customers = useListCustomerAccounts({ q: query });
  const [account, setAccount] = useState("");
  const [kind, setKind] = useState<Kind>("review");
  const [contact, setContact] = useState("");
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const eligibility = useGetAskEligibility({ account_id: account }, { query: { enabled: Boolean(account) } });
  const blocked = eligibility.data && !eligibility.data.ok ? eligibility.data.reason : null;
  const problem = !account ? "Pick the customer" : blocked;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      await create.mutateAsync({ data: { account_id: account, kind, ...(contact.trim() ? { contact_name: contact.trim() } : {}), ...(note.trim() ? { note: note.trim() } : {}) } });
      toast.success("Ask logged");
      onMade();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The ask wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="Log an ask"
      description="Record an ask you made to a customer. The CRM sends nothing."
      footer={
        <>
          {tried && !blocked && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} disabled={Boolean(blocked)} onClick={() => void save()}>
            Log the ask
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
        {blocked ? (
          <p role="alert" className="rounded-md border border-danger px-3 py-2 text-sm text-danger">
            {blocked}
          </p>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="What you asked for">
            <Select value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
              {KINDS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Who you asked (optional)">
            <Input value={contact} onChange={(event) => setContact(event.target.value)} placeholder="Jo Park" />
          </Field>
        </div>
        <Field label="Note (optional)">
          <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} placeholder="Asked for a G2 review after the go-live call" />
        </Field>
      </form>
    </Dialog>
  );
}
