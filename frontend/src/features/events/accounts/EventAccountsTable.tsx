import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { getListEventAccountsQueryKey, matchEventAccount, rankEventNotAttending, setEventAccountOwners, useListEventAccounts } from "@/shared/api/generated/event-accounts/event-accounts";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { useCan } from "@/shared/session/me";
import { Badge, Button, Checkbox, EmptyState, ErrorState, Skeleton, toast } from "@/shared/ui";

import { SlotButton } from "../SlotRun";
import { TierSegmentFilter, type TierSegment } from "@/features/accounts/TierSegmentFilter";
import { EventAccountBulk } from "./EventAccountBulk";
import { EventOwnerFilters } from "./EventAccountFilters";
import { NO_OWNER_FILTER, ownersFit, type OwnerFilter } from "./ownerFilter";
import { EventNotAFit } from "./EventNotAFit";
import { crmState, matchLabel } from "./format";
import { ImportAccountsDialog } from "./ImportAccountsDialog";
import { OwnerPicker } from "./OwnerPicker";
import { SequenceStartDialog } from "./SequenceStartDialog";
import { GROUPS, GROUP_LABEL, GROUP_TONE, type GroupKey } from "./labels";

/** The list shows this many companies at first and the rest on "Show more", so a 250-company list is not one endless page. */
export const PAGE_SIZE = 50;
/** One row: a stacked card below lg, a grid row with these columns from lg up. */
const ROW_GRID = "lg:grid lg:grid-cols-[minmax(0,2fr)_12rem_minmax(8rem,1.1fr)_minmax(14rem,1.5fr)_minmax(14rem,1.5fr)_auto] lg:items-start lg:gap-x-3";
const CELL_LABEL = "text-xs font-medium text-fg-muted lg:sr-only";

/** The event's account list: a chip per group, each company's CRM state, and AE and SDR pickers. Exported for the event page's Accounts tab. */
/** The account sits on one of the tiers and in one of the segments asked for; nothing asked shows everything. */
const hit = (value: string | null | undefined, asked: string[]) => !asked.length || (value ? asked.includes(value) : asked.includes("__empty__"));
const fits = (item: { abm_tier?: string | null; segment?: string | null }, narrow: TierSegment) => hit(item.abm_tier, narrow.abm_tier) && hit(item.segment, narrow.segment);

export function EventAccountsTable({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const [group, setGroup] = useState<GroupKey | null>(null);
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [importing, setImporting] = useState(false);
  const [starting, setStarting] = useState(false);
  const [ownRow, setOwnRow] = useState<{ id: string; group: GroupKey } | null>(null);
  const { data, isLoading, isError } = useListEventAccounts(eventId);
  const mayRank = useCan("manage_sourcing");
  const [narrow, setNarrow] = useState<TierSegment>({ abm_tier: [], segment: [] });
  const [owners, setOwners] = useState<OwnerFilter>(NO_OWNER_FILTER);
  const [picked, setPicked] = useState<string[]>([]);
  const { data: team } = useListTeamMembers();
  useEffect(() => setLimit(PAGE_SIZE), [group]);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListEventAccountsQueryKey(eventId) });
  const guarded = async (work: () => Promise<unknown>) => {
    try {
      await work();
      await refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };
  if (isLoading) return <Skeleton className="h-40" />;
  if (isError || !data) return <ErrorState title="Couldn't load this event's accounts" />;
  const items = data.items.filter((item) => (!group || item.group === group) && fits(item, narrow) && ownersFit(item, owners));
  const shown = items.slice(0, limit);
  const members = team ?? [];
  // Only what is on screen counts as ticked: a filter that hides a ticked company un-ticks it for the bulk action.
  const ticked = items.filter((item) => picked.includes(item.id)).map((item) => item.id);
  const toggle = (id: string, on: boolean) => setPicked(on ? [...picked, id] : picked.filter((x) => x !== id));
  return (
    <div className="flex flex-col gap-3" data-tour="event-accounts">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setGroup(null)} aria-pressed={group === null}>
          <Badge tone={group === null ? "info" : "neutral"}>All {data.total}</Badge>
        </button>
        {GROUPS.map((key) => (
          <button key={key} type="button" onClick={() => setGroup(key)} aria-pressed={group === key} data-tour={`event-group-${key}`}>
            <Badge tone={group === key ? GROUP_TONE[key] : "neutral"}>
              {GROUP_LABEL[key]} {data.by_group[key] ?? 0}
            </Badge>
          </button>
        ))}
        {data.unowned ? <Badge tone="danger">{data.unowned} with no owner</Badge> : null}
        <TierSegmentFilter value={narrow} onChange={setNarrow} />
        <EventOwnerFilters value={owners} onChange={setOwners} team={members} rows={data.items} />
      </div>
      {mayRank ? (
        <div className="flex min-w-0 flex-col gap-1" data-tour="event-rank-not-attending">
          <SlotButton slot="events.not_attending_rank" run={() => rankEventNotAttending(eventId)} refresh={refresh} note="Asked. Ranked companies show in the list below when it is ready.">Rank companies not going</SlotButton>
          <span className="text-xs text-fg-muted">Scores companies we work that are not on this list. It only adds a score and a reason to companies marked not attending; no owner changes.</span>
        </div>
      ) : null}
      {data.can_edit ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" onClick={() => setImporting(true)} data-tour="event-import">
            Import list
          </Button>
          <Button variant="ghost" disabled={!group} onClick={() => setStarting(true)} data-tour="event-start-sequence">
            Start sequence for a group
          </Button>
          {!group ? <span className="text-xs text-fg-muted">Pick a group above first.</span> : <span className="text-xs text-fg-muted">For {GROUP_LABEL[group]}.</span>}
        </div>
      ) : null}
      {data.can_edit && items.length ? (
        <div className="flex flex-wrap items-center gap-3" data-tour="event-bulk">
          <Checkbox label={`Tick all ${items.length} that match the filters`} checked={ticked.length === items.length} indeterminate={ticked.length > 0 && ticked.length < items.length} onChange={(on) => setPicked(on ? items.map((item) => item.id) : [])} />
          <span className="text-xs text-fg-muted">{ticked.length ? null : `Tick all ${items.length} that match the filters`}</span>
          {ticked.length ? <EventAccountBulk eventId={eventId} rows={ticked} team={members} onDone={(failed) => { setPicked(failed); void refresh(); }} /> : null}
        </div>
      ) : null}
      {items.length === 0 ? (
        <EmptyState title={owners.ae.length || owners.sdr.length || owners.status.length || group || narrow.abm_tier.length || narrow.segment.length ? "No accounts match these filters" : "No accounts here yet"} description="Import a list of past attendees or sponsors to start." />
      ) : (
        <div role="table" aria-label="Accounts for this event" className="rounded-md border border-line text-sm" data-layout="cards-below-lg">
          <div role="row" className={`${ROW_GRID} hidden bg-surface-overlay px-3 py-2 text-xs text-fg-muted`}>
            <span role="columnheader">Company</span>
            <span role="columnheader">Group</span>
            <span role="columnheader">In the CRM</span>
            <span role="columnheader">AE</span>
            <span role="columnheader">SDR</span>
            <span role="columnheader"><span className="sr-only">Actions</span></span>
          </div>
          <ul role="rowgroup" className="divide-y divide-line">
            {shown.map((item) => {
              const state = crmState(item);
              return (
                <li key={item.id} role="row" className={`flex flex-col gap-2 px-3 py-3 ${ROW_GRID}`}>
                  <div role="cell" className="flex min-w-0 items-start gap-2">
                    {data.can_edit ? <span className="pt-0.5"><Checkbox label={`Tick ${item.name}`} checked={ticked.includes(item.id)} onChange={(on) => toggle(item.id, on)} /></span> : null}
                    <div className="min-w-0">
                    <div className="font-medium break-words text-fg">{item.name}</div>
                    {item.domain ? <div className="text-xs break-words text-fg-muted">{item.domain}</div> : null}
                    <div className="text-xs text-fg-muted">{matchLabel(item.match_kind)}</div>
                    {item.rank_score != null ? <div className="text-xs break-words text-fg-muted" data-testid="rank-line">Rank score {item.rank_score}{item.offer_ticket ? " · Offer a ticket" : ""}{item.rank_reason ? ` · ${item.rank_reason}` : ""}</div> : null}
                    {!item.matched && item.suggested_id && data.can_edit ? (
                      <button type="button" className="mt-0.5 block text-left text-xs break-words text-accent underline" onClick={() => guarded(() => matchEventAccount(eventId, item.id, { account_id: item.suggested_id! }))}>
                        Same as {item.suggested_name}? Link it
                      </button>
                    ) : null}
                    </div>
                  </div>
                  <div role="cell" className="flex flex-wrap items-center gap-1.5">
                    <Badge tone={GROUP_TONE[item.group]}>{GROUP_LABEL[item.group]}</Badge>
                  </div>
                  <div role="cell" className="flex min-w-0 flex-col items-start gap-0.5">
                    <span className={CELL_LABEL}>In the CRM</span>
                    <Badge tone={state.tone}>{state.label}</Badge>
                    {state.detail ? <span className="text-xs break-words text-fg-muted">{state.detail}</span> : null}
                    <EventNotAFit accountId={item.account_id} name={item.name} status={item.status} />
                  </div>
                  {(["ae", "sdr"] as const).map((slot) => (
                    <div key={slot} role="cell" className="flex min-w-0 flex-col gap-0.5">
                      <span className={CELL_LABEL}>{slot.toUpperCase()}</span>
                      {data.can_edit ? (
                        <OwnerPicker
                          label={`${slot.toUpperCase()} for ${item.name}`}
                          owner={item[slot]}
                          team={members}
                          onPick={(id) => guarded(() => setEventAccountOwners(eventId, item.id, slot === "ae" ? { set_ae: true, ae_id: id } : { set_sdr: true, sdr_id: id }))}
                        />
                      ) : (
                        <span className="break-words">{item[slot]?.name ?? "No one"}</span>
                      )}
                    </div>
                  ))}
                  <div role="cell">
                    {item.mine && item.matched && !data.can_edit ? (
                      <Button variant="ghost" onClick={() => setOwnRow({ id: item.id, group: item.group })}>
                        Start sequence
                      </Button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
          {items.length > shown.length ? (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-3 py-2 text-xs text-fg-muted">
              <span>Showing {shown.length} of {items.length}</span>
              <Button variant="ghost" size="sm" onClick={() => setLimit(limit + PAGE_SIZE)}>Show {Math.min(PAGE_SIZE, items.length - shown.length)} more</Button>
            </div>
          ) : null}
        </div>
      )}
      <ImportAccountsDialog eventId={eventId} open={importing} onClose={() => setImporting(false)} />
      {ownRow ? <SequenceStartDialog eventId={eventId} group={ownRow.group} accountId={ownRow.id} open onClose={() => setOwnRow(null)} /> : null}
      {group ? <SequenceStartDialog eventId={eventId} group={group} open={starting} onClose={() => setStarting(false)} /> : null}
    </div>
  );
}
