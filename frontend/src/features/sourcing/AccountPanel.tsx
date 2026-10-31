import { useGetSourcingAccount } from "@/shared/api/generated/sourcing/sourcing";
import { Dialog, ErrorState, Skeleton } from "@/shared/ui";
import { ContactsReview } from "./ContactsReview";
import { EvidenceDetails } from "./EvidenceDetails";

/** A backlog account in a side panel: the people found for it, to review, and the evidence behind it, which only reads as its decision has been made. */
export function AccountPanel({ accountId, onClose }: { accountId: string | null; onClose: () => void }) {
  const query = useGetSourcingAccount(accountId ?? "", { query: { enabled: Boolean(accountId) } });
  const account = query.data;
  return (
    <Dialog open={accountId !== null} onOpenChange={(open) => !open && onClose()} side="right" title={account?.company_name ?? "Researched account"} description={account?.domain}>
      {query.isLoading ? <Skeleton className="m-5 h-64" /> : null}
      {query.error ? <ErrorState title="This account didn't load" /> : null}
      {account ? (
        <>
          <ContactsReview accountId={account.id} />
          <div className="-mx-5">
            <EvidenceDetails account={account} />
          </div>
        </>
      ) : null}
    </Dialog>
  );
}
