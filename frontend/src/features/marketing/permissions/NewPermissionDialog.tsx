import { useState } from "react";

import { useCreateClientPermission, useListCustomerAccounts } from "@/shared/api/generated/advocacy/advocacy";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { KINDS, RECORDED, STATUS } from "./permissions";

type Kind = (typeof KINDS)[number]["value"];
type Recorded = (typeof RECORDED)[number];

/** Record what a customer has agreed to (or that we asked). A granted one needs who agreed and the sign-off. Nothing is sent to the customer from here. */
export function NewPermissionDialog({ onClose, onMade }: { onClose: () => void; onMade: (id: string) => void }) {
  const create = useCreateClientPermission();
  const [query, setQuery] = useState("");
  const customers = useListCustomerAccounts({ q: query });
  const [account, setAccount] = useState("");
  const [kind, setKind] = useState<Kind>("case_study");
  const [status, setStatus] = useState<Recorded>("requested");
  const [who, setWho] = useState("");
  const [title, setTitle] = useState("");
  const [scope, setScope] = useState("");
  const [proof, setProof] = useState("");
  const [expires, setExpires] = useState("");
  const [tried, setTried] = useState(false);
  const granted = status === "granted";
  const problem = !account ? "Pick the customer" : granted && !who.trim() ? "Say who at the customer agreed" : granted && !proof.trim() ? "Add the sign-off: a link to the file or the email" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      const made = await create.mutateAsync({
        data: {
          account_id: account,
          kind,
          status,
          ...(who.trim() ? { granted_by_name: who.trim() } : {}),
          ...(title.trim() ? { granted_by_title: title.trim() } : {}),
          ...(scope.trim() ? { scope: scope.trim() } : {}),
          ...(proof.trim() ? { evidence_url: proof.trim() } : {}),
          ...(expires ? { expires_on: expires } : {}),
        },
      });
      toast.success("Permission recorded");
      onMade(made.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The permission wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="Record a permission"
      description="What a customer has agreed to let us use. Only customers (a Closed Won deal) can have one."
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
          <Field label="What for">
            <Select value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
              {KINDS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Where it stands">
            <Select value={status} onChange={(event) => setStatus(event.target.value as Recorded)}>
              {RECORDED.map((value) => (
                <option key={value} value={value}>
                  {STATUS[value].label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={granted ? "Who agreed" : "Who agreed (if known)"}>
            <Input value={who} onChange={(event) => setWho(event.target.value)} placeholder="Jo Park" />
          </Field>
          <Field label="Their title (optional)">
            <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="VP Customer Success" />
          </Field>
        </div>
        <Field label="What they agreed to (optional)">
          <Textarea rows={3} value={scope} onChange={(event) => setScope(event.target.value)} placeholder="Named case study with the 40% number, on our site and LinkedIn" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={granted ? "Sign-off (link to the file or email)" : "Sign-off link (optional)"}>
            <Input value={proof} onChange={(event) => setProof(event.target.value)} placeholder="https://drive.google.com/..." />
          </Field>
          <Field label="Ends on (optional)">
            <Input type="date" value={expires} onChange={(event) => setExpires(event.target.value)} />
          </Field>
        </div>
      </form>
    </Dialog>
  );
}
