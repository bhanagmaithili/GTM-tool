import { keepPreviousData } from "@tanstack/react-query";
import { ListPlus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import type { ProspectListItem, ProspectOptions } from "@/shared/api/generated/model";
import { EnrollDialog } from "@/features/sequences/EnrollDialog";
import { summaryLine } from "@/features/timeline/summaryLine";
import { useGetCampaignTimelineSummaries } from "@/shared/api/generated/timeline/timeline";
import { formatRelative } from "@/shared/lib/format";
import { Avatar, Button, Checkbox, Skeleton, type RowSelection } from "@/shared/ui";
import { CampaignCell } from "./CampaignCell";
import { BuyingRoleTag, TopFlag } from "./ProspectFlags";
import { OptionTag } from "./ProspectCells";
import { ProspectReviewActions } from "./ProspectReviewActions";
import { RestoreProspect } from "./RestoreProspect";
import { ReachCell } from "./ReachCell";
import { useRefreshProspects } from "./useRefreshProspects";

function summaryOf(rows: ProspectListItem[]): string {
  const reached = rows.filter((p) => p.last_touch_at || p.calls).length;
  const states = rows.map((p) => p.campaign?.latest_state);
  const positive = states.filter((state) => state === "positive" || state === "meeting").length;
  const no = states.filter((state) => state === "negative").length;
  const waiting = states.filter((state) => state === "sent").length;
  return [`${rows.length} ${rows.length === 1 ? "person" : "people"}`, `${reached} reached`, positive ? `${positive} positive` : null, no ? `${no} not interested` : null, waiting ? `${waiting} no reply yet` : null].filter(Boolean).join(", ");
}

interface Props {
  rows: ProspectListItem[] | undefined;
  options: ProspectOptions | undefined;
  now: Date;
  linkState: object;
  onCall?: (p: ProspectListItem) => void;
  /** On the list of who's waiting: the buttons take the place of the campaign and last touch, as in the table. */
  review?: boolean;
  /** They may add people to a sequence, so each account offers everyone at once. */
  canEnroll?: boolean;
  /** The same selection as the table: it feeds the page's bulk bar. */
  selection?: RowSelection;
}

/** People under each account, with the account's story in one line. */
export function AccountGroups({ rows, options, now, linkState, onCall, review = false, canEnroll = false, selection }: Props) {
  const refresh = useRefreshProspects();
  const [enrolling, setEnrolling] = useState<{ id: string; name: string } | null>(null);
  const accountIds = useMemo(() => [...new Set((rows ?? []).flatMap((row) => (row.account ? [row.account.id] : [])))], [rows]);
  // Everyone at each account, as on its People tab, not just who's on this page. Until it's in, the page's own count stands in.
  const summaries = useGetCampaignTimelineSummaries({ account_id: accountIds }, { query: { enabled: accountIds.length > 0, placeholderData: keepPreviousData, staleTime: 60_000 } });
  const setMany = (ids: string[], on: boolean) => {
    if (!selection) return;
    const next = new Set(selection.selected);
    for (const id of ids) {
      if (on) next.add(id);
      else next.delete(id);
    }
    selection.onChange(next);
  };
  // Written out in full so Tailwind sees each class.
  const columns = review
    ? selection ? "md:grid-cols-[1.5rem_minmax(0,2fr)_9rem_10rem_9rem_14rem]" : "md:grid-cols-[minmax(0,2fr)_9rem_10rem_9rem_14rem]"
    : selection ? "md:grid-cols-[1.5rem_minmax(0,2fr)_9rem_10rem_10rem_9rem_6rem]" : "md:grid-cols-[minmax(0,2fr)_9rem_10rem_10rem_9rem_6rem]";
  if (!rows) return <Skeleton className="m-4 h-64" />;
  const groups = new Map<string, ProspectListItem[]>();
  for (const row of rows) groups.set(row.account?.id ?? "none", [...(groups.get(row.account?.id ?? "none") ?? []), row]);
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      {[...groups.values()].map((people) => {
        const account = people[0].account;
        const ticked = selection ? people.filter((p) => selection.selected.has(p.id)).length : 0;
        return (
          <section key={account?.id ?? "none"} className="border-b border-line">
            <header className="flex flex-wrap items-center gap-x-3 gap-y-0.5 bg-surface-raised px-4 py-1 md:px-6">
              {selection ? <Checkbox label={`Select everyone at ${account?.name ?? "no account"}`} checked={ticked === people.length} indeterminate={ticked > 0 && ticked < people.length} onChange={(on) => setMany(people.map((p) => p.id), on)} /> : null}
              {account ? (
                <Link to={`/accounts/${account.id}`} className="text-sm font-medium text-fg hover:underline">
                  {account.name}
                </Link>
              ) : (
                <span className="text-sm font-medium text-fg-muted">No account</span>
              )}
              <span className="text-xs text-fg-subtle">{account && summaries.data?.[account.id] ? summaryLine(summaries.data[account.id]) : summaryOf(people)}</span>
              {account && canEnroll ? (
                <Button size="xs" variant="ghost" className="ml-auto" onClick={() => setEnrolling(account)}>
                  <ListPlus /> Add everyone
                </Button>
              ) : null}
            </header>
            <ul className="divide-y divide-line-subtle">
              {people.map((p) => (
                <li key={p.id} className={`grid items-center gap-x-4 px-4 py-1.5 text-sm md:px-6 ${columns}`}>
                  {selection ? <Checkbox label={`Select ${p.name}`} checked={selection.selected.has(p.id)} onChange={(on) => setMany([p.id], on)} /> : null}
                  <Link to={`/prospects/${p.id}`} state={linkState} className="flex min-w-0 items-center gap-2.5">
                    <Avatar name={p.name} />
                    <span className="min-w-0">
                      <span className="flex min-w-0 items-center gap-1.5">
                        <span className="truncate font-medium text-fg hover:underline">{p.name}</span>
                        <TopFlag prospect={p} now={now} />
                      </span>
                      <span className="block truncate text-xs text-fg-subtle">{p.title ?? "No title"}</span>
                    </span>
                  </Link>
                  <span className="max-md:hidden">{p.buying_role ? <BuyingRoleTag value={p.buying_role} /> : <span className="text-fg-subtle">—</span>}</span>
                  <span className="max-md:hidden">
                    <ReachCell p={p} now={now} onCall={onCall} />
                  </span>
                  {review ? null : (
                    <span className="max-md:hidden">
                      <CampaignCell p={p} />
                    </span>
                  )}
                  <span className="whitespace-nowrap max-md:hidden">{p.call_disposition ? <OptionTag options={options?.call_outcomes} value={p.call_disposition} /> : <span className="text-fg-subtle">Not called</span>}</span>
                  {review ? (
                    <span className="flex justify-end max-md:hidden">{p.prospect_status === "pending_review" ? <ProspectReviewActions prospectId={p.id} sdrId={p.sdr?.id} ownerId={p.owner?.id} name={p.name} account={p.account ? { id: p.account.id, name: p.account.name } : null} /> : p.prospect_status === "rejected" ? <RestoreProspect prospectId={p.id} name={p.name} /> : null}</span>
                  ) : (
                    <span className="whitespace-nowrap text-fg-muted max-md:hidden">{p.last_touch_at ? formatRelative(p.last_touch_at, now) : "Never"}</span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      {enrolling ? <EnrollDialog account={enrolling} onClose={() => setEnrolling(null)} onDone={refresh} /> : null}
    </div>
  );
}
