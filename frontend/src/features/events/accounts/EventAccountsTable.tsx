import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListEventAccountsQueryKey, matchEventAccount, setEventAccountOwners, useListEventAccounts } from "@/shared/api/generated/event-accounts/event-accounts";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, EmptyState, ErrorState, Select, Skeleton, toast } from "@/shared/ui";

import { ImportAccountsDialog } from "./ImportAccountsDialog";
import { SequenceStartDialog } from "./SequenceStartDialog";
import { GROUPS, GROUP_LABEL, GROUP_TONE, type GroupKey } from "./labels";

/** The event's account list: a chip per group, each company's CRM state, and AE and SDR pickers. Exported for the event page's Accounts tab. */
export function EventAccountsTable({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const [group, setGroup] = useState<GroupKey | null>(null);
  const [importing, setImporting] = useState(false);
  const [starting, setStarting] = useState(false);
  const [ownRow, setOwnRow] = useState<{ id: string; group: GroupKey } | null>(null);
  const { data, isLoading, isError } = useListEventAccounts(eventId);
  const { data: team } = useListTeamMembers();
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
  const items = data.items.filter((item) => !group || item.group === group);
  const people = (team ?? []).map((person) => (
    <option key={person.id} value={person.id}>
      {person.name}
    </option>
  ));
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
        <span className="flex-1" />
        {data.can_edit ? (
          <>
            <Button variant="ghost" disabled={!group} onClick={() => setStarting(true)} data-tour="event-start-sequence">
              Start sequence
            </Button>
            <Button variant="primary" onClick={() => setImporting(true)} data-tour="event-import">
              Import list
            </Button>
          </>
        ) : null}
      </div>
      {items.length === 0 ? (
        <EmptyState title="No accounts here yet" description="Import a list of past attendees or sponsors to start." />
      ) : (
        <div className="overflow-x-auto rounded-md border border-line">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="bg-surface-overlay text-xs text-fg-muted">
              <tr>
                <th className="px-3 py-2">Company</th>
                <th className="px-3 py-2">Group</th>
                <th className="px-3 py-2">In the CRM</th>
                <th className="px-3 py-2">AE</th>
                <th className="px-3 py-2">SDR</th>
                <th className="px-3 py-2"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {items.map((item) => (
                <tr key={item.id}>
                  <td className="px-3 py-2">
                    <div className="font-medium text-fg">{item.name}</div>
                    <div className="text-xs text-fg-muted">{item.domain}</div>
                    {!item.matched ? (
                      <div className="text-xs text-fg-muted">
                        Not matched to an account.{" "}
                        {item.suggested_id && data.can_edit ? (
                          <button type="button" className="text-accent underline" onClick={() => guarded(() => matchEventAccount(eventId, item.id, { account_id: item.suggested_id! }))}>
                            Same as {item.suggested_name}?
                          </button>
                        ) : null}
                      </div>
                    ) : null}
                  </td>
                  <td className="px-3 py-2">
                    <Badge tone={GROUP_TONE[item.group]}>{GROUP_LABEL[item.group]}</Badge>
                  </td>
                  <td className="px-3 py-2 text-xs text-fg-muted">
                    {item.deal_stage ? `Deal at ${item.deal_stage.replace(/_/g, " ")}${item.deal_owner ? `, ${item.deal_owner.name}` : ""}` : item.status ? item.status.replace(/_/g, " ") : "Nothing yet"}
                  </td>
                  {(["ae", "sdr"] as const).map((slot) => (
                    <td key={slot} className="px-3 py-2">
                      {data.can_edit ? (
                        <Select
                          aria-label={`${slot.toUpperCase()} for ${item.name}`}
                          value={item[slot]?.id ?? ""}
                          onChange={(event) => guarded(() => setEventAccountOwners(eventId, item.id, slot === "ae" ? { set_ae: true, ae_id: event.target.value || null } : { set_sdr: true, sdr_id: event.target.value || null }))}
                        >
                          <option value="">No one</option>
                          {people}
                          {item[slot] && !(team ?? []).some((person) => person.id === item[slot]?.id) ? <option value={item[slot]!.id} disabled>{item[slot]!.name}</option> : null}
                        </Select>
                      ) : (
                        <span>{item[slot]?.name ?? "No one"}</span>
                      )}
                    </td>
                  ))}
                  <td className="px-3 py-2">
                    {item.mine && item.matched && !data.can_edit ? (
                      <Button variant="ghost" onClick={() => setOwnRow({ id: item.id, group: item.group })}>
                        Start sequence
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ImportAccountsDialog eventId={eventId} open={importing} onClose={() => setImporting(false)} />
      {ownRow ? <SequenceStartDialog eventId={eventId} group={ownRow.group} accountId={ownRow.id} open onClose={() => setOwnRow(null)} /> : null}
      {group ? <SequenceStartDialog eventId={eventId} group={group} open={starting} onClose={() => setStarting(false)} /> : null}
    </div>
  );
}
