import { useMutation } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useState } from "react";

import type { AccountDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { updateDomains } from "@/shared/api/legacyAccounts";
import { Button, InlineEdit, Input, Tag, toast } from "@/shared/ui";
import { AiAcceptedDomains } from "./AiAcceptedDomains";
import { useRefreshAccounts } from "./useRefreshAccounts";

const clean = (value: string) =>
  value
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, "")
    .replace(/^www\./, "")
    .split("/")[0];

/**
 * The website and the other domains the company uses (acquisitions, rebrands).
 * Prospects whose email matches any of them land on this account.
 */
export function AccountDomains({ account, canEdit }: { account: AccountDetail; canEdit: boolean }) {
  const refresh = useRefreshAccounts();
  const [adding, setAdding] = useState(false);
  const [alias, setAlias] = useState("");
  const save = useMutation({
    mutationFn: (change: { domain?: string; additional_domains?: string[] }) => updateDomains(account.id, change),
    onSuccess: () => {
      refresh(account.id);
      setAdding(false);
      setAlias("");
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't save the domain"),
  });
  const addAlias = () => {
    const domain = clean(alias);
    if (!domain || domain === account.domain || account.additional_domains.includes(domain)) return setAdding(false);
    save.mutate({ additional_domains: [...account.additional_domains, domain] });
  };

  return (
    <div className="flex flex-col gap-1.5 py-0.5">
      <InlineEdit
        label="Website"
        value={account.domain_unresolved ? null : account.domain}
        emptyLabel="No real domain yet: add the website"
        readOnly={!canEdit}
        onSave={async (value) => {
          if (value && clean(value) !== account.domain) await save.mutateAsync({ domain: clean(value) });
        }}
      />
      <div className="flex flex-wrap items-center gap-1">
        {account.additional_domains.map((domain) => (
          <Tag key={domain}>
            {domain}
            {canEdit ? (
              <button
                type="button"
                aria-label={`Remove ${domain}`}
                className="-mr-1 ml-0.5 rounded hover:text-fg"
                onClick={() => save.mutate({ additional_domains: account.additional_domains.filter((d) => d !== domain) })}
              >
                <X className="size-3" />
              </button>
            ) : null}
          </Tag>
        ))}
        <AiAcceptedDomains accountId={account.id} canEdit={canEdit} />
        {canEdit && !adding ? (
          <Button size="sm" variant="ghost" onClick={() => setAdding(true)}>
            <Plus /> Other domain
          </Button>
        ) : null}
      </div>
      {adding ? (
        <form
          className="flex items-center gap-1.5"
          onSubmit={(event) => {
            event.preventDefault();
            addAlias();
          }}
        >
          <Input autoFocus value={alias} onChange={(event) => setAlias(event.target.value)} placeholder="acquired-brand.com" aria-label="Other domain" className="h-7" />
          <Button size="sm" type="submit" loading={save.isPending}>
            Add
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setAdding(false)}>
            Cancel
          </Button>
        </form>
      ) : null}
    </div>
  );
}
