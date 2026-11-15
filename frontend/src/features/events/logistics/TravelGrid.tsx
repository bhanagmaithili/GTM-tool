import { useState } from "react";

import { eventLogisticsAddTraveller, eventLogisticsChangeTraveller, eventLogisticsRemoveTraveller } from "@/shared/api/generated/event-logistics/event-logistics";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import type { Traveller } from "@/shared/api/generated/model";
import { Button, Card, CardBody, CardHeader, EmptyState, Input, Select, Skeleton, Tag } from "@/shared/ui";
import { ITEM_STATUS, money, useLogistics } from "./shared";

const REGIONS = { california: "California", central_us: "Central US", east_coast: "East Coast", london: "London", other: "Other" } as const;
const COLOR = { pending: "amber", done: "green", not_needed: "gray" } as const;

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
  const labels = data.travellers[0]?.items ?? [];
  const setItem = (t: Traveller, key: string, fields: object) => change(() => eventLogisticsChangeTraveller(eventId, t.id, { items: { [key]: fields } }));
  return (
    <Card data-tour="event-travel">
      <CardHeader title="Travel" />
      <CardBody className="flex flex-col gap-3">
        {data.travellers.length === 0 ? <EmptyState title="Nobody is on the travel list yet" /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-fg-muted">
                  <th className="py-1 pr-3">Traveller</th>
                  {labels.map((item) => <th key={item.key} className="px-2 py-1">{item.label}</th>)}
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.travellers.map((t) => (
                  <tr key={t.id} className="border-t border-line-subtle align-top">
                    <td className="py-2 pr-3"><p className="font-medium">{t.user.name}</p><p className="text-xs text-fg-muted">{t.international ? "International" : "Domestic"}{t.region ? ` · ${REGIONS[t.region]}` : ""}</p></td>
                    {t.items.map((item) => (
                      <td key={item.key} className="px-2 py-2">
                        {editable ? (
                          <Select aria-label={`${t.user.name} ${item.label}`} value={item.status} disabled={busy} onChange={(e) => void setItem(t, item.key, { status: e.target.value })}>
                            {Object.entries(ITEM_STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                          </Select>
                        ) : <Tag color={COLOR[item.status]}>{ITEM_STATUS[item.status]}</Tag>}
                        {item.suggestion && item.status === "pending" ? <p className="mt-1 text-xs text-fg-muted">Suggested: {item.suggestion}</p> : null}
                        {item.note ? <p className="mt-1 text-xs text-fg-muted">{item.note}</p> : null}
                        {item.amount ? <p className="text-xs text-fg-muted">{money(item.amount, item.currency, item.vat_included)}</p> : null}
                        {editable ? <Input aria-label={`${t.user.name} ${item.label} note`} placeholder="Note" className="mt-1" defaultValue={item.note ?? ""} onBlur={(e) => { if (e.target.value !== (item.note ?? "")) void setItem(t, item.key, { note: e.target.value || null }); }} /> : null}
                      </td>
                    ))}
                    <td className="py-2">{editable ? <Button size="xs" variant="ghost" disabled={busy} onClick={() => void change(async () => { await eventLogisticsRemoveTraveller(eventId, t.id); })}>Remove</Button> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {editable ? (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (person) void change(() => eventLogisticsAddTraveller(eventId, { user_id: person, international: abroad, region: (region || null) as never })).then(() => setPerson("")); }}>
            <Select aria-label="Traveller" value={person} onChange={(e) => setPerson(e.target.value)} className="w-48">
              <option value="">Add a traveller</option>
              {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </Select>
            <Select aria-label="Region" value={region} onChange={(e) => setRegion(e.target.value)} className="w-40">
              <option value="">Region</option>
              {Object.entries(REGIONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
            <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={abroad} onChange={(e) => setAbroad(e.target.checked)} /> International</label>
            <Button type="submit" size="sm" disabled={!person || busy}>Add traveller</Button>
          </form>
        ) : null}
      </CardBody>
    </Card>
  );
}
