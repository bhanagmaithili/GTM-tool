import { useState } from "react";

import { useCreateClientFact, useListFactCustomers } from "@/shared/api/generated/client-facts/client-facts";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { KINDS } from "./facts";

type Kind = (typeof KINDS)[number]["value"];
const TYPED = "__typed__"; // the customer is not an account in the CRM: its name is typed

/** Add a fact about a customer. It starts as a draft that can't be used: someone else approves it once it has its figure and its source. Nothing is sent. */
export function NewFactDialog({ onClose, onMade }: { onClose: () => void; onMade: (id: string) => void }) {
  const create = useCreateClientFact();
  const [query, setQuery] = useState("");
  const customers = useListFactCustomers({ q: query });
  const [account, setAccount] = useState("");
  const [typedName, setTypedName] = useState("");
  const [kind, setKind] = useState<Kind>("number");
  const [named, setNamed] = useState(true);
  const [standsIn, setStandsIn] = useState("");
  const [claim, setClaim] = useState("");
  const [value, setValue] = useState("");
  const [source, setSource] = useState("");
  const [expires, setExpires] = useState("");
  const [notes, setNotes] = useState("");
  const [tried, setTried] = useState(false);
  const typed = account === TYPED;
  const problem = !account ? "Pick the customer" : typed && !typedName.trim() ? "Type the customer's name" : !claim.trim() ? "Say what the fact is" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      const made = await create.mutateAsync({
        data: {
          ...(typed ? { customer_name: typedName.trim() } : { account_id: account }),
          kind,
          ...(named ? {} : { named: false, ...(standsIn.trim() ? { anonymised_name: standsIn.trim() } : {}) }),
          claim: claim.trim(),
          ...(value.trim() ? { value: value.trim() } : {}),
          ...(source.trim() ? { source_url: source.trim() } : {}),
          ...(expires ? { expires_on: expires } : {}),
          ...(notes.trim() ? { notes: notes.trim() } : {}),
        },
      });
      toast.success("Fact added");
      onMade(made.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The fact wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="Add a fact"
      description="A number or claim about a customer: any account in the CRM, or a customer that is not in the CRM, typed by name."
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
        <Field label="Find an account">
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search accounts by name" />
        </Field>
        <Field label="Customer">
          <Select value={account} onChange={(event) => setAccount(event.target.value)}>
            <option value="">Pick a customer</option>
            <option value={TYPED}>Not in the CRM: type the name</option>
            {customers.data?.map((customer) => (
              <option key={customer.id} value={customer.id}>
                {customer.name}
              </option>
            ))}
          </Select>
        </Field>
        {typed ? (
          <Field label="Customer name">
            <Input value={typedName} onChange={(event) => setTypedName(event.target.value)} placeholder="Keka" />
          </Field>
        ) : null}
        <Field label="Show the customer's name?">
          <Select value={named ? "named" : "anonymised"} onChange={(event) => setNamed(event.target.value === "named")}>
            <option value="named">Named: content may name them</option>
            <option value="anonymised">Anonymised: never named or sent</option>
          </Select>
        </Field>
        {named ? null : (
          <>
            <Field label="What stands in for the customer (optional)" hint="Sent instead of the name. Empty: &quot;a customer&quot;.">
              <Input maxLength={200} value={standsIn} onChange={(event) => setStandsIn(event.target.value)} placeholder="a UK payroll and HR software provider" />
            </Field>
            <p className="text-sm text-fg-muted">Write the fact without the customer's name. It can't be approved while the words still name them.</p>
          </>
        )}
        <Field label="The fact, in words">
          <Input value={claim} onChange={(event) => setClaim(event.target.value)} placeholder="Cut onboarding from 14 to 6 weeks" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Kind">
            <Select value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
              {KINDS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="The figure (needed to approve)">
            <Input value={value} onChange={(event) => setValue(event.target.value)} placeholder="6 weeks" />
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Source (needed to approve)">
            <Input value={source} onChange={(event) => setSource(event.target.value)} placeholder="https://mail.google.com/..." />
          </Field>
          <Field label="Ends on (optional)">
            <Input type="date" value={expires} onChange={(event) => setExpires(event.target.value)} />
          </Field>
        </div>
        <Field label="Notes (optional)">
          <Textarea rows={2} value={notes} onChange={(event) => setNotes(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
