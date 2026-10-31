import { useGetSourcingAccount } from "@/shared/api/generated/sourcing/sourcing";
import { Dialog, ErrorState, Skeleton } from "@/shared/ui";
import { EvidenceDetails } from "./EvidenceDetails";

/** The evidence behind a backlog account, in a side panel. Its decision has been made, so this one only reads. */
export function AccountPanel({ accountId, onClose }: { accountId: string | null; onClose: () => void }) {
  const query = useGetSourcingAccount(accountId ?? "", { query: { enabled: Boolean(accountId) } });
  const account = query.data;
  return (
    <Dialog open={accountId !== null} onOpenChange={(open) => !open && onClose()} side="right" title={account?.company_name ?? "Researched account"} description={account?.domain}>
      {query.isLoading ? <Skeleton className="m-5 h-64" /> : null}
      {query.error ? <ErrorState title="This account didn't load" /> : null}
      {account ? (
        <div className="-mx-5">
          <EvidenceDetails account={account} />
        </div>
      ) : null}
    </Dialog>
  );
}
