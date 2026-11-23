import { useState } from "react";

import { eventLogisticsChangeBoothItem, eventLogisticsGenerateBooth } from "@/shared/api/generated/event-logistics/event-logistics";
import type { BoothItem, TeamMember } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Button, EmptyState, Select, Skeleton, Tag } from "@/shared/ui";
import { CostFields } from "./CostFields";
import { OwnerDue } from "./OwnerDue";
import { Panel, StatusOptions } from "./Section";
import { BOOTH_STATUS, costBody, emptyCost, humanise, money, useLogistics } from "./shared";

const GROUPS = ["Structure", "Furniture", "Power and screens", "Engagement", "Small items", "Organiser services"];

function Row({ item, editable, busy, team, onChange }: { item: BoothItem; editable: boolean; busy: boolean; team: TeamMember[]; onChange: (fields: object) => void }) {
  const [cost, setCost] = useState(item.amount ? { amount: item.amount, currency: item.currency ?? "USD", vat: item.vat_included == null ? ("" as const) : item.vat_included ? ("yes" as const) : ("no" as const) } : emptyCost());
  return (
    <li className="flex flex-wrap items-center gap-2 py-1.5 text-sm">
      <span className="min-w-52 flex-1">{item.name}{item.qty > 1 ? <span className="text-fg-muted"> × {item.qty}</span> : null}</span>
      {editable ? (
        <>
          <Select aria-label={`${item.name} status`} className="w-auto min-w-56" value={item.status ?? ""} disabled={busy} onChange={(e) => onChange({ status: e.target.value || undefined })}>
            <option value="" disabled>Not decided</option>
            <StatusOptions value={item.status} map={BOOTH_STATUS} />
          </Select>
          <span onBlur={() => { const next = costBody(cost); if (next.amount !== (item.amount ?? null) || next.currency !== (item.currency ?? null)) onChange(next); }}>
            <CostFields label={item.name} value={cost} onChange={setCost} />
          </span>
        </>
      ) : (
        <>
          {item.status ? <Tag color={item.status === "covered_by_package" ? "blue" : "gray"}>{(BOOTH_STATUS as Record<string, string>)[item.status] ?? humanise(item.status)}</Tag> : <span className="text-xs text-fg-subtle">Not decided</span>}
          <span className="text-xs text-fg-muted">{money(item.amount, item.currency, item.vat_included)}</span>
        </>
      )}
      <OwnerDue label={item.name} owner={item.owner} due={item.due_date} open={!["have", "covered_by_package", "not_needed"].includes(item.status ?? "")} editable={editable} busy={busy} team={team} onChange={onChange} />
    </li>
  );
}

/** Every item a booth needs. What the organiser's package covers is ticked, never hidden. */
export function BoothChecklist({ eventId }: { eventId: string }) {
  const { data, query, busy, change } = useLogistics(eventId);
  const team = useListTeamMembers({ query: { enabled: Boolean(data?.can_edit), staleTime: 5 * 60_000 } }).data ?? [];
  if (query.isLoading) return <Skeleton className="h-40" />;
  if (!data) return null;
  const { booth_decided: decided, booth_total: total, booth_covered: covered } = data.summary;
  return (
    <Panel title="Booth" tour="event-booth" bodyClass="gap-4" summary={`${decided} of ${total} decided${covered ? ` · ${covered} covered by the package` : ""}`}>
        {total === 0 ? (
          <EmptyState title="No booth checklist yet" action={data.can_edit ? <Button size="sm" disabled={busy} onClick={() => void change(() => eventLogisticsGenerateBooth(eventId))}>Start the booth checklist</Button> : undefined} />
        ) : (
          <p className="-mb-2 text-xs text-fg-subtle">Have it = done</p>
        )}
        {total === 0 ? null : (
          [...GROUPS, ...new Set(data.booth.map((i) => i.group).filter((g) => !GROUPS.includes(g)))].map((group) => {
            const items = data.booth.filter((i) => i.group === group);
            return items.length ? (
              <section key={group}>
                <h3 className="mb-1 text-xs font-medium text-fg-muted">{group}</h3>
                <ul className="divide-y divide-line-subtle">
                  {items.map((i) => <Row key={`${i.id}:${i.status}:${i.amount}:${i.owner?.id}:${i.due_date}`} item={i} editable={data.can_edit} busy={busy} team={team} onChange={(fields) => void change(() => eventLogisticsChangeBoothItem(eventId, i.id, fields))} />)}
                </ul>
              </section>
            ) : null;
          })
        )}
        {total > 0 && data.can_edit ? <div><Button size="xs" variant="ghost" disabled={busy} onClick={() => void change(() => eventLogisticsGenerateBooth(eventId))}>Add any missing standard items</Button></div> : null}
    </Panel>
  );
}

