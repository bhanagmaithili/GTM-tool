import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { getCampaignPeople } from "@/shared/api/generated/accounts/accounts";
import type { DesignationValue } from "@/features/people/designation";
import { formatNumber } from "@/shared/lib/format";
import { Spinner, Switch } from "@/shared/ui";
import { EnrollDialog } from "@/features/sequences/EnrollDialog";

const plural = (n: number, one: string, many = `${one}s`) => `${formatNumber(n)} ${n === 1 ? one : many}`;

/** Add the people at the picked accounts to a sequence: the same dialog, checks and reasons as on Prospects. */
export function AccountsEnrollDialog({ accountIds, onlyFree: startOnlyFree, designation, onClose, onDone }: { accountIds: string[]; onlyFree: boolean; designation?: DesignationValue; onClose: () => void; onDone: () => void }) {
  const [onlyFree, setOnlyFree] = useState(startOnlyFree);
  const titles = designation?.titles ?? [];
  const contains = designation?.contains.trim() ?? "";
  const found = useQuery({
    queryKey: ["campaign-people", accountIds.join(","), onlyFree, titles.join("|"), contains],
    queryFn: () => getCampaignPeople({ account_ids: accountIds, only_free: onlyFree, designation: titles, designation_contains: contains || undefined }),
    staleTime: 30_000,
    placeholderData: (previous) => previous,
  });
  const data = found.data;
  const intro = (
    <div className="flex flex-col gap-2 rounded-md border border-line px-3 py-2.5">
      {data ? (
        <p className="text-fg">
          {data.people ? `${plural(data.people, "person", "people")}${titles.length || contains ? " with that designation" : ""} at ${plural(data.accounts - data.accounts_without_people, "account")}.` : "Nobody to add at these accounts."}
          {data.accounts_without_people ? ` ${plural(data.accounts_without_people, "account")} ${data.accounts_without_people === 1 ? "has" : "have"} nobody to add: left out.` : ""}
        </p>
      ) : found.isError ? (
        <p className="text-danger">Couldn&apos;t read who is at these accounts. Close this and try again.</p>
      ) : (
        <p className="flex items-center gap-2 text-fg-muted">
          <Spinner className="size-3.5" /> Reading who is at these accounts…
        </p>
      )}
      <div>
        <label className="flex items-center justify-between gap-3 text-fg">
          <span>
            Only people not in a sequence
            <span className="block text-xs text-fg-muted">Leave out anyone who is, or ever was, in a sequence. Anyone else the checks below don&apos;t allow is left out with the reason.</span>
          </span>
          <Switch label="Only people not in a sequence" checked={onlyFree} onChange={setOnlyFree} />
        </label>
      </div>
    </div>
  );
  return <EnrollDialog prospectIds={data?.prospect_ids ?? []} intro={intro} onClose={onClose} onDone={onDone} />;
}
