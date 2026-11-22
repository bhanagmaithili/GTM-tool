import { useState } from "react";

import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Field, Input, Select } from "@/shared/ui";
import { useListFactCustomers } from "@/shared/api/generated/client-facts/client-facts";

/** For a piece whose approval goes to the account owner (a case study): which customer account it is about, from the accounts that have an owner. Saved on the piece through the same change the old drawer uses (account_id). A link only: nothing is sent to the account. */
export function AccountPicker({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const [query, setQuery] = useState("");
  const accounts = useListFactCustomers({ q: query }, { query: { enabled: piece.can_edit } }); // the same list the old drawer uses: no new route
  const options = [...(accounts.data ?? [])];
  if (piece.account && !options.some((option) => option.id === piece.account?.id)) options.unshift({ id: piece.account.id, name: piece.account.name });
  return (
    <section aria-label="Customer account" className="flex flex-col gap-2 rounded-md border border-line-subtle p-3">
      <p className="text-sm font-medium">Customer account</p>
      <p className="text-sm text-fg-muted">This piece goes to the account owner for approval, so pick the customer account it is about (one that has an owner; an account without one is refused when you send it). It is a link only: nothing is sent to the account.</p>
      <Field label="Find an account">
        <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search accounts by name" />
      </Field>
      <Field label="Account">
        <Select disabled={busy} value={piece.account?.id ?? ""} onChange={(event) => save({ account_id: event.target.value || null })}>
          <option value="">Pick an account</option>
          {options.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
        </Select>
      </Field>
    </section>
  );
}
