import { RefreshCw } from "lucide-react";
import { useState } from "react";

import { commentOnSourcedAccounts, useGetSourcingAccount } from "@/shared/api/generated/sourcing/sourcing";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { EvidenceDetails } from "./EvidenceDetails";
import { AgencyActions } from "./AgencyActions";
import { formatDateTime } from "@/shared/lib/format";
import { canReview, RESEARCH_REQUEST } from "./evidence";
import type { ReviewAction } from "./QueueRowActions";
import { reportError, reportResult, useRefreshSourcing } from "./useRefreshSourcing";

/** "More details": opens in place under the row, with the decision repeated at the bottom. */
export function AccountAccordion({ accountId, onAction }: { accountId: string; onAction: (action: ReviewAction, id: string) => void }) {
  const query = useGetSourcingAccount(accountId, { query: { refetchInterval: 20_000 } });
  const refresh = useRefreshSourcing();
  const [refreshing, setRefreshing] = useState(false);
  if (query.isLoading) return <Skeleton className="m-4 h-64" />;
  if (query.error || !query.data) return <ErrorState title="This account didn't load" />;
  const account = query.data;
  const reviewable = canReview(account);
  const agency = account.status === "agency_review";
  const reResearch = async () => {
    setRefreshing(true);
    try {
      reportResult(await commentOnSourcedAccounts({ ids: [accountId], text: RESEARCH_REQUEST }), () => "Sent back to Studio for full evidence");
      refresh();
    } catch (error) {
      reportError(error, "Couldn't send it back");
    } finally {
      setRefreshing(false);
    }
  };
  return (
    <div className="bg-surface">
      {!account.has_full_evidence ? (
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-sm md:px-6">
          <span className="text-fg-muted">{account.channel === "event" ? `This company is on ${account.source_label ?? "an event"}'s list and has no CRM account yet. Approving makes the account.` : account.channel === "import" ? `${account.routing_notes[0]?.reason ?? "Imported"} (${formatDateTime(account.created_at)}). Company research hasn't run on it. Approving makes the account.` : agency ? "This came from an intent check. Company research hasn't run yet." : "This result is from before Studio carried full evidence."}{account.status === "rework_requested" ? " It's with Studio now." : ""}</span>
          {(reviewable || agency) && account.status !== "rework_requested" ? (
            <Button size="sm" disabled={refreshing} onClick={reResearch}>
              <RefreshCw aria-hidden className="size-3.5" /> {agency ? "Research this account" : "Re-research for full evidence"}
            </Button>
          ) : null}
        </div>
      ) : null}
      <EvidenceDetails account={account} />
      {account.status === "agency_review" ? (
        <div className="flex justify-end border-t border-line-subtle px-4 py-2.5 md:px-6">
          <AgencyActions id={accountId} company={account.company_name} onApprove={() => onAction("approve", accountId)} />
        </div>
      ) : null}
      {reviewable ? (
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line-subtle px-4 py-2.5 md:px-6" data-tour="research-actions">
          <Button size="sm" variant="ghost" onClick={() => onAction("comment", accountId)}>
            Comment
          </Button>
          <Button size="sm" variant="ghost" onClick={() => onAction("ignore", accountId)}>
            Ignore
          </Button>
          <Button size="sm" variant="primary" onClick={() => onAction("approve", accountId)}>
            Approve
          </Button>
        </div>
      ) : null}
    </div>
  );
}
