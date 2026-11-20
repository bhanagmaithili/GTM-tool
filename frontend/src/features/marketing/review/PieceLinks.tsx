import { useState } from "react";

import { useListClientFacts, useListFactCustomers } from "@/shared/api/generated/client-facts/client-facts";
import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Checkbox, Field, Input, Select, Tag } from "@/shared/ui";
import { STATUS as FACT_STATUS } from "../facts/facts";

/** Which customer a piece is about and which approved facts it uses. A case study, or any piece that names a customer, can't be approved without that customer's sign-off, and a fact that isn't approved or has expired blocks approval too. Read-only unless you may edit it. */
export function PieceLinks({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const [query, setQuery] = useState("");
  const customers = useListFactCustomers({ q: query }, { query: { enabled: piece.can_edit } });
  const approved = useListClientFacts({ account_id: piece.account?.id ?? "", status: "approved" }, { query: { enabled: piece.can_edit && !!piece.account } });
  const chosen = new Set(piece.facts.map((fact) => fact.id));
  const options = [...(customers.data ?? [])];
  if (piece.account && !options.some((option) => option.id === piece.account?.id)) options.unshift({ id: piece.account.id, name: piece.account.name });
  const toggle = (id: string, on: boolean) => save({ fact_ids: [...(on ? [...chosen, id] : [...chosen].filter((x) => x !== id))] });

  if (!piece.can_edit) {
    return (
      <section aria-label="Customer and facts" className="flex flex-col gap-1 text-sm">
        <h3 className="text-sm font-medium">Customer and facts</h3>
        <p className="text-fg-muted">{piece.account ? `About ${piece.account.name}` : "Not about a particular customer."}</p>
        {piece.facts.map((fact) => (
          <p key={fact.id} className="flex flex-wrap items-center gap-2">
            <span>{fact.claim}</span>
            <Tag color={FACT_STATUS[fact.status]?.color ?? "gray"}>{FACT_STATUS[fact.status]?.label ?? fact.status}</Tag>
          </p>
        ))}
      </section>
    );
  }
  return (
    <section aria-label="Customer and facts" className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">Customer and facts</h3>
      <Field label="Find a customer">
        <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search customers by name" />
      </Field>
      <Field label="Customer it is about" hint={`${piece.kind === "case_study" ? "Needed for a case study. " : ""}Naming a customer means their sign-off must be on record before this can be approved.`}>
        <Select disabled={busy} value={piece.account?.id ?? ""} onChange={(event) => save({ account_id: event.target.value || null })}>
          <option value="">No customer</option>
          {options.map((customer) => (
            <option key={customer.id} value={customer.id}>
              {customer.name}
            </option>
          ))}
        </Select>
      </Field>
      {piece.account ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm text-fg-muted">Approved facts about {piece.account.name} this piece uses</legend>
          {(approved.data ?? []).length === 0 ? <p className="text-sm text-fg-muted">No approved facts for this customer yet. Add and approve one under Customers › Approved facts.</p> : null}
          {(approved.data ?? []).map((fact) => (
            <div key={fact.id} className="flex items-start gap-2 text-sm">
              <Checkbox checked={chosen.has(fact.id)} label={fact.claim} onChange={(on) => toggle(fact.id, on)} />
              <span>{fact.claim}</span>
            </div>
          ))}
          {piece.facts.filter((fact) => fact.status !== "approved").map((fact) => (
            <p key={fact.id} role="alert" className="text-sm text-danger">
              “{fact.claim}” is {fact.status === "expired" ? "expired" : fact.status === "retired" ? "retired" : "not approved yet"}: it blocks approval until you remove it or it is approved again.
            </p>
          ))}
        </fieldset>
      ) : null}
    </section>
  );
}
