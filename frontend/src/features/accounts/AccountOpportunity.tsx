import { useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Target } from "lucide-react";
import { useState } from "react";

import { getGetAccountOpportunityQueryKey, updateAccountOpportunity, useGetAccountOpportunity } from "@/shared/api/generated/accounts/accounts";
import type { OpportunityField } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Button, Card, CardBody, CardHeader, InlineEdit, Skeleton, toast } from "@/shared/ui";
import { useRefreshAccounts } from "./useRefreshAccounts";

const GROUPS = [
  { group: "opportunity", title: "Opportunity" },
  { group: "meddpicc", title: "MEDDPICC" },
] as const;

function display(field: OpportunityField) {
  const value = field.value;
  if (!value) return undefined;
  if (field.kind === "money") return money(Number(value));
  if (field.kind === "number") return formatNumber(Number(value));
  if (field.kind === "percent") return `${value}%`;
  if (field.kind === "date") return formatDay(value);
  return undefined;
}

function editorKind(field: OpportunityField) {
  if (field.kind === "long") return "textarea";
  return field.kind === "date" ? "date" : "text";
}

/** The deal facts and MEDDPICC notes AEs keep on the account itself; each deal keeps its own MEDDPICC too. */
export function AccountOpportunity({ account, canEdit }: { account: { id: string; version: number }; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const opportunity = useGetAccountOpportunity(account.id);
  const [showEmpty, setShowEmpty] = useState(false);
  const data = opportunity.data;
  if (opportunity.isLoading) return <Skeleton className="h-24" />;
  if (!data) return null;
  const filled = data.fields.filter((field) => field.value).length;
  if (!filled && !canEdit) return null;

  const save = async (key: string, value: string | null) => {
    try {
      // Either read may be the newer one: other edits on the page bump the account's version too.
      const saved = await updateAccountOpportunity(account.id, { version: Math.max(data.version, account.version), values: { [key]: value } });
      queryClient.setQueryData(getGetAccountOpportunityQueryKey(account.id), saved);
      refresh(account.id);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
      if (isApiError(error) && error.status === 409) void opportunity.refetch();
      throw error;
    }
  };

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex items-center gap-2">
            <Target aria-hidden className="size-4 text-fg-muted" /> Opportunity details
          </span>
        }
        actions={
          canEdit && filled < data.fields.length ? (
            <Button size="sm" variant="ghost" onClick={() => setShowEmpty(!showEmpty)}>
              {showEmpty ? "Hide empty fields" : filled ? "Show all fields" : "Add details"}
            </Button>
          ) : null
        }
      />
      <CardBody className="flex flex-col gap-4">
        <p className="text-xs text-fg-muted">
          Account-level deal facts and MEDDPICC notes, as AEs kept them before deals carried their own. Each deal's MEDDPICC is on its page.
        </p>
        {!filled && !showEmpty ? <p className="text-sm text-fg-muted">Nothing filled in yet.</p> : null}
        {GROUPS.map(({ group, title }) => {
          const fields = data.fields.filter((field) => field.group === group && (showEmpty || field.value));
          if (!fields.length) return null;
          return (
            <section key={group}>
              <h3 className="mb-1.5 text-xs font-semibold tracking-wide text-fg-muted uppercase">{title}</h3>
              <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
                {fields.map((field) => (
                  <div key={field.key} className={field.kind === "long" ? "min-w-0 sm:col-span-2" : "min-w-0"}>
                    <dt className="text-xs text-fg-muted">{field.label}</dt>
                    <dd className="flex min-w-0 items-center gap-1">
                      <InlineEdit
                        label={field.label}
                        value={field.value}
                        display={display(field)}
                        kind={editorKind(field)}
                        emptyLabel="Add"
                        readOnly={!canEdit}
                        onSave={(value) => save(field.key, value)}
                        className="min-w-0 flex-1"
                      />
                      {field.kind === "url" && field.value?.startsWith("http") ? (
                        <a href={field.value} target="_blank" rel="noreferrer" aria-label={`Open ${field.label}`} className="shrink-0 rounded p-1 text-fg-muted hover:text-fg">
                          <ExternalLink className="size-3.5" />
                        </a>
                      ) : null}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          );
        })}
      </CardBody>
    </Card>
  );
}
