import { useQueryClient } from "@tanstack/react-query";
import { Lightbulb } from "lucide-react";

import { getGetProposalsQueryKey, useDecideProposal, useGetProposals, useRunProposals } from "@/shared/api/generated/marketing-abm/marketing-abm";
import type { ProposalRow } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Card, CardHeader, EmptyState, Skeleton, Tag, toast } from "@/shared/ui";

const WORDS: Record<ProposalRow["action"], string> = { keep: "Keep", replace: "Replace", add: "Add" };

/** Propose Tier 1 changes (C25-1): Studio suggests keep, replace or add; a person decides each. Nothing changes a tier until it is approved. No card for people the server refuses. */
export function ProposalsCard() {
  const query = useGetProposals({ query: { retry: false } });
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetProposalsQueryKey() });
  const fail = (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't work");
  const run = useRunProposals({ mutation: { onSuccess: () => toast.success("Asked Studio. Suggestions appear here when it answers."), onError: fail } });
  const decide = useDecideProposal({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  if (query.isError) return null;
  const data = query.data;
  return (
    <Card className="min-w-0">
      <CardHeader
        title={<span className="inline-flex items-center gap-2"><Lightbulb aria-hidden className="size-4 text-fg-muted" /> Suggested Tier 1 changes</span>}
        actions={data ? <Button disabled={!data.can_run || run.isPending} loading={run.isPending} title={data.why_not ?? undefined} onClick={() => run.mutate()}>Propose Tier 1 changes</Button> : undefined}
      />
      <p className="px-4 pb-2 text-xs text-fg-muted">Studio suggests which accounts to keep, replace or add. Nothing changes until someone approves it. Nothing is sent.</p>
      {!data ? <Skeleton className="m-4 h-16" /> : data.rows.length === 0 ? (
        <EmptyState title="No suggestions waiting" description={data.can_run ? "Press Propose Tier 1 changes to ask for some." : (data.why_not ?? "")} />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {data.rows.map((row) => (
            <li key={row.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0 text-sm">
                <p className="flex flex-wrap items-center gap-2"><Tag>{WORDS[row.action]}</Tag><span className="font-medium">{row.account_name}</span>{row.replaces_name ? <span className="text-fg-muted">instead of {row.replaces_name}</span> : null}</p>
                <p className="mt-1 text-fg-muted">{row.reason}</p>
                {row.evidence_url ? <a className="text-xs text-accent underline" href={row.evidence_url} target="_blank" rel="noreferrer">Evidence</a> : null}
                {!row.company_id ? <p className="text-xs text-warning">No single account matches this name yet.</p> : null}
              </div>
              {data.can_decide ? (
                <div className="flex shrink-0 gap-2">
                  <Button disabled={decide.isPending} onClick={() => decide.mutate({ rowId: row.id, data: { approve: false } })}>Decline</Button>
                  <Button variant="primary" disabled={decide.isPending || !row.company_id} onClick={() => decide.mutate({ rowId: row.id, data: { approve: true } })}>Approve</Button>
                </div>
              ) : <p className="text-xs text-fg-muted">{data.tier1_count < data.first_list ? `The first ${data.first_list} are approved by the owner.` : "Only people named as Tier 1 approvers decide."}</p>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
