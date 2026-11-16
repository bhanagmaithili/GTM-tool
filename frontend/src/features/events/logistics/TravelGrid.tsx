import { useState } from "react";

import { eventLogisticsAddTraveller, eventLogisticsChangeTraveller, eventLogisticsRemoveTraveller } from "@/shared/api/generated/event-logistics/event-logistics";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import type { Traveller } from "@/shared/api/generated/model";
import { Button, EmptyState, Input, Select, Skeleton, Tag } from "@/shared/ui";
import { Panel, StatusOptions } from "./Section";
import { humanise, ITEM_STATUS, money, useLogistics } from "./shared";

const REGIONS = { california: "California", central_us: "Central US", east_coast: "East Coast", london: "London", other: "Other" } as const;
const COLOR: Record<string, "amber" | "green" | "gray"> = { pending: "amber", done: "green", not_needed: "gray" };

/** One row per traveller; each travel item is pending, done or not needed, with a note and a cost. */
export function TravelGrid({ eventId }: { eventId: string }) {
  const { data, query, busy, change } = useLogistics(eventId);
  const team = useListTeamMembers({ query: { enabled: Boolean(data?.can_edit) } }).data ?? [];
  const [person, setPerson] = useState("");
  const [abroad, setAbroad] = useState(false);
  const [region, setRegion] = useState("");
  if (query.isLoading) return <Skeleton className="h-40" />;
  if (!data) return null;
  const editable = data.can_edit;
  const setItem = (t: Traveller, key: string, fields: object) => change(() => eventLogisticsChangeTraveller(eventId, t.id, { items: { [key]: fields } }));
  return (
    <Panel title="Travel" tour="event-travel" bodyClass="gap-3">
        {data.travellers.length === 0 ? <EmptyState title="Nobody is on the travel list yet" /> : (
          <ul className="divide-y divide-line-subtle">
            {data.travellers.map((t) => (
              <li key={t.id} className="py-3 first:pt-0">
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <div className="min-w-48 flex-1"><p className="text-sm font-medium">{t.user.name}</p><p className="text-xs text-fg-muted">{t.international ? "International" : "Domestic"}{t.region ? ` · ${REGIONS[t.region]}` : ""}</p></div>
                  {editable ? <Button size="xs" variant="ghost" disabled={busy} onClick={() => void change(async () => { await eventLogisticsRemoveTraveller(eventId, t.id); })}>Remove</Button> : null}
                </div>
                <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(14rem,1fr))]">
                  {t.items.map((item) => (
                    <div key={item.key} className="flex min-w-0 flex-col gap-1">
                      <p className="text-xs font-medium text-fg-muted">{item.label}</p>
                      {editable ? (
                        <Select aria-label={`${t.user.name} ${item.label}`} value={item.status} disabled={busy} onChange={(e) => void setItem(t, item.key, { status: e.target.value })}>
                          <StatusOptions value={item.status} map={ITEM_STATUS} />
                        </Select>
                      ) : <div><Tag color={COLOR[item.status] ?? "gray"}>{(ITEM_STATUS as Record<string, string>)[item.status] ?? humanise(item.status)}</Tag></div>}
                      {item.suggestion && item.status === "pending" ? <p className="text-xs text-fg-muted">Suggested: {item.suggestion}</p> : null}
                      {item.note ? <p className="text-xs text-fg-muted">{item.note}</p> : null}
                      {item.amount ? <p className="text-xs text-fg-muted">{money(item.amount, item.currency, item.vat_included)}</p> : null}
                      {editable ? <Input aria-label={`${t.user.name} ${item.label} note`} placeholder="Note" defaultValue={item.note ?? ""} onBlur={(e) => { if (e.target.value !== (item.note ?? "")) void setItem(t, item.key, { note: e.target.value || null }); }} /> : null}
                    </div>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        )}
        {editable ? (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (person) void change(() => eventLogisticsAddTraveller(eventId, { user_id: person, international: abroad, region: (region || null) as never })).then(() => setPerson("")); }}>
            <Select aria-label="Traveller" value={person} onChange={(e) => setPerson(e.target.value)} className="w-auto min-w-52">
              <option value="">Add a traveller</option>
              {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </Select>
            <Select aria-label="Region" value={region} onChange={(e) => setRegion(e.target.value)} className="w-auto min-w-40">
              <option value="">Region</option>
              {Object.entries(REGIONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
            <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={abroad} onChange={(e) => setAbroad(e.target.checked)} /> International</label>
            <Button type="submit" size="sm" disabled={!person || busy}>Add traveller</Button>
          </form>
        ) : null}
    </Panel>
  );
}
