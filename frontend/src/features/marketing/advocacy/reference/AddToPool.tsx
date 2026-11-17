import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { referenceMarketing } from "@/features/advocacy/referenceApi";
import { useListCustomerAccounts } from "@/shared/api/generated/advocacy/advocacy";
import { Button, Field, Input, Select, toast } from "@/shared/ui";

/** Put a customer in the pool. They are only offered for a request while a granted, unexpired reference permission is on record. */
export function AddToPool() {
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [account, setAccount] = useState("");
  const customers = useListCustomerAccounts({ q: query });
  const add = useMutation({
    mutationFn: () => referenceMarketing.addToPool(account),
    onSuccess: () => {
      setAccount("");
      void queryClient.invalidateQueries({ queryKey: ["reference-pool"] });
      void queryClient.invalidateQueries({ queryKey: ["reference-tally"] });
    },
    onError: () => toast.error("That customer couldn't be added: it may already be in the pool."),
  });
  return (
    <form
      className="flex flex-wrap items-end gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (account) add.mutate();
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
      <Button type="submit" disabled={!account || add.isPending}>
        Add to the pool
      </Button>
    </form>
  );
}
