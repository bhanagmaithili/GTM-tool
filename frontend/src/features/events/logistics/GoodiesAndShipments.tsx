import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import {
  eventGoodsAddGoodiesItem, eventGoodsChangeGoodiesItem, eventGoodsListGoodiesInventory, getEventGoodsListGoodiesInventoryQueryKey, eventLogisticsAddShipment, eventLogisticsAskForGoodiesSuggestion, getEventLogisticsGoodiesSuggestionQueryKey, useEventLogisticsGoodiesSuggestion,
  eventLogisticsAllocateGoodies, eventLogisticsChangeAllocation, eventLogisticsChangeShipment, eventLogisticsRemoveAllocation, eventLogisticsRemoveShipment,
  useEventGoodsListGoodiesInventory,
} from "@/shared/api/generated/event-logistics/event-logistics";
import { Badge, Button, EmptyState, Field, Input, Select, Skeleton, Tag } from "@/shared/ui";
import { SlotButton } from "../SlotRun";
import { suggestionText } from "../suggestionText";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { OwnerDue } from "./OwnerDue";
import { Panel, StatusOptions } from "./Section";
import { CostFields } from "./CostFields";
import { costBody, emptyCost, humanise, money, optionsWith, SHIPMENT_CLOSED, SHIPMENT_STATUS, useLogistics } from "./shared";

const LOCATION = { sf_office: "SF office", india_office: "India office" } as const;
const SHIPMENT = SHIPMENT_STATUS;

/** The standing stock: what we own and where it is, apart from any one event. */
export function GoodiesInventory({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const { data, isLoading } = useEventGoodsListGoodiesInventory({ query: { refetchOnMount: "always" } });  // it is on its own tab now: always show what events have taken since
  const [item, setItem] = useState("");
  const [quantity, setQuantity] = useState("0");
  const [location, setLocation] = useState<keyof typeof LOCATION>("sf_office");
  if (isLoading) return <Skeleton className="h-24" />;
  const save = async (work: () => ReturnType<typeof eventGoodsListGoodiesInventory>) => queryClient.setQueryData(getEventGoodsListGoodiesInventoryQueryKey(), await work());
  return (
    <Panel title="Goodies inventory" tour="event-inventory">
        {data?.length ? (
          <ul className="divide-y divide-line-subtle text-sm">
            {data.map((row) => (
              <li key={row.id} className="flex flex-wrap items-center gap-2 py-1.5">
                <span className="min-w-40 flex-1 font-medium">{row.item}</span>
                <Tag>{row.kind}</Tag>
                <span className="text-xs text-fg-muted">{LOCATION[row.location as keyof typeof LOCATION] ?? humanise(row.location)} · {row.condition}{row.reusable ? " · reusable" : ""}</span>
                {canEdit ? <Input aria-label={`${row.item} quantity`} type="number" min={0} className="w-24" defaultValue={row.quantity} onBlur={(e) => { if (Number(e.target.value) !== row.quantity) void save(() => eventGoodsChangeGoodiesItem(row.id, { quantity: Number(e.target.value) })); }} /> : <span>{row.quantity}</span>}
                {(row.allocated_to_upcoming ?? 0) > row.quantity ? <Badge tone="danger">Short by {(row.allocated_to_upcoming ?? 0) - row.quantity}</Badge> : row.allocated_to_upcoming ? <span className="text-xs text-fg-muted">{row.allocated_to_upcoming} planned for events</span> : null}
              </li>
            ))}
          </ul>
        ) : <EmptyState title="Nothing in the inventory yet" />}
        {canEdit ? (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (item.trim()) void save(() => eventGoodsAddGoodiesItem({ item: item.trim(), quantity: Number(quantity) || 0, location })).then(() => setItem("")); }}>
            <Input aria-label="Item" placeholder="Item" className="w-48" value={item} onChange={(e) => setItem(e.target.value)} />
            <Input aria-label="Quantity" type="number" min={0} className="w-24" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
            <Select aria-label="Where it is" className="w-auto min-w-40" value={location} onChange={(e) => setLocation(e.target.value as keyof typeof LOCATION)}>
              {Object.entries(LOCATION).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
            <Button type="submit" size="sm" disabled={!item.trim()}>Add to inventory</Button>
          </form>
        ) : null}
    </Panel>
  );
}

/** What the goodies agent last suggested to take, with the button that asks it. A suggestion only: nothing is allocated from it. */
function GoodiesSuggestion({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const { data } = useEventLogisticsGoodiesSuggestion(eventId, { query: { refetchInterval: (query) => (["queued", "running"].includes(query.state.data?.status ?? "") ? 6000 : false) } });
  const refresh = () => queryClient.invalidateQueries({ queryKey: getEventLogisticsGoodiesSuggestionQueryKey(eventId) });
  const rows = [...(data?.items ?? []), ...(data?.premium_gifts ?? [])] as Record<string, unknown>[];
  return (
    <div className="flex min-w-0 flex-col gap-2" data-tour="event-goodies-suggest">
      <SlotButton slot="events.goodies_qty" run={() => eventLogisticsAskForGoodiesSuggestion(eventId)} refresh={refresh} disabled={data?.status === "queued" || data?.status === "running"} note="Asked. Suggested quantities show below when ready.">Suggest quantities</SlotButton>
      {data?.status === "failed" && data.error ? <p role="alert" className="min-w-0 text-sm break-words text-danger">The last suggestion failed: {data.error}</p> : null}
      {rows.length ? (
        <div className="min-w-0 rounded-md border border-line bg-surface-overlay p-3">
          <h4 className="text-sm font-medium text-fg">Suggested by the agent ({rows.length})</h4>
          <p className="text-xs text-fg-muted">For reference only: nothing is allocated from it. Allocate below.</p>
          <ul className="mt-2 flex flex-col gap-1.5 text-sm">
            {rows.map((one, index) => { const line = suggestionText(one); return <li key={index} className="min-w-0 break-words"><span className="font-medium text-fg">{line.name}</span>{line.detail ? <span className="block text-xs text-fg-muted">{line.detail}</span> : null}</li>; })}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export function Goodies({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const logistics = useLogistics(eventId);
  const { data, busy } = logistics;
  // The stock on the Setup tab counts what events take, so every allocation change refreshes it too.
  const change: typeof logistics.change = async (work, fallback) => {
    await logistics.change(work, fallback);
    await queryClient.invalidateQueries({ queryKey: getEventGoodsListGoodiesInventoryQueryKey() });
  };
  const stock = useEventGoodsListGoodiesInventory().data ?? [];
  const [pick, setPick] = useState("");
  const [qty, setQty] = useState("1");
  const [guest, setGuest] = useState("");
  if (!data) return null;
  return (
    <Panel title="Goodies for this event" tour="event-goodies">
        <p className="text-xs text-fg-muted">What we own is kept once, under <Link to="/events?tab=setup" className="underline">Setup on the Events page</Link>. Taking goodies for this event updates it straight away.</p>
        {data.can_edit ? <GoodiesSuggestion eventId={eventId} /> : null}
        {data.goodies.length ? (
          <ul className="divide-y divide-line-subtle text-sm">
            {data.goodies.map((g) => (
              <li key={g.id} className="flex flex-wrap items-center gap-2 py-1.5">
                <span className="min-w-40 flex-1">{g.qty} × {g.item}{g.assigned_guest ? <span className="text-fg-muted"> for {g.assigned_guest}</span> : null}</span>
                {g.shortfall > 0 ? <Badge tone="danger">Short by {g.shortfall}</Badge> : null}
                {data.can_edit ? (
                  <>
                    <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={Boolean(g.given_at)} disabled={busy} onChange={(e) => void change(() => eventLogisticsChangeAllocation(eventId, g.id, { given: e.target.checked }))} /> Given</label>
                    <Button size="xs" variant="ghost" disabled={busy} onClick={() => void change(async () => { await eventLogisticsRemoveAllocation(eventId, g.id); })}>Remove</Button>
                  </>
                ) : g.given_at ? <Tag color="green">Given</Tag> : null}
              </li>
            ))}
          </ul>
        ) : <EmptyState title="No goodies allocated yet" />}
        {data.can_edit ? (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (pick) void change(() => eventLogisticsAllocateGoodies(eventId, { item_id: pick, qty: Number(qty) || 1, assigned_guest: guest.trim() || null })).then(() => setGuest("")); }}>
            <Select aria-label="Goodie" className="w-auto min-w-52" value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Take from inventory</option>
              {stock.map((s) => <option key={s.id} value={s.id}>{s.item} ({s.quantity})</option>)}
            </Select>
            <Input aria-label="How many" type="number" min={1} className="w-20" value={qty} onChange={(e) => setQty(e.target.value)} />
            <Input aria-label="Guest it is for" placeholder="Guest, for a premium gift" className="w-56" value={guest} onChange={(e) => setGuest(e.target.value)} />
            <Button type="submit" size="sm" disabled={!pick || busy}>Allocate</Button>
          </form>
        ) : null}
    </Panel>
  );
}

export function Shipments({ eventId }: { eventId: string }) {
  const { data, busy, change } = useLogistics(eventId);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [carrier, setCarrier] = useState("");
  const [back, setBack] = useState(false);
  const [cost, setCost] = useState(emptyCost());
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const team = useListTeamMembers({ query: { enabled: Boolean(data?.can_edit), staleTime: 5 * 60_000 } }).data ?? [];
  if (!data) return null;
  return (
    <Panel title="Shipments" tour="event-shipments">
        {data.shipments.length ? (
          <ul className="divide-y divide-line-subtle text-sm">
            {data.shipments.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2 py-1.5">
                <span className="min-w-52 flex-1">{s.from_place || "?"} to {s.to_place || "?"}{s.items ? <span className="text-fg-muted"> · {s.items}</span> : null}</span>
                <span className="text-xs text-fg-muted">{[s.carrier, s.tracking, s.eta ? `arrives ${s.eta}` : null, s.return_label ? "return label" : null, money(s.amount, s.currency, s.vat_included)].filter(Boolean).join(" · ")}</span>
                {data.can_edit ? (
                  <>
                    <Select aria-label={`Shipment ${s.from_place ?? ""} status`} className="w-auto min-w-40" value={s.status} disabled={busy} onChange={(e) => void change(() => eventLogisticsChangeShipment(eventId, s.id, { status: e.target.value as never }))}>
                      <StatusOptions value={s.status} map={SHIPMENT} />
                    </Select>
                    <Button size="xs" variant="ghost" disabled={busy} onClick={() => void change(async () => { await eventLogisticsRemoveShipment(eventId, s.id); })}>Remove</Button>
                  </>
                ) : <Tag>{SHIPMENT[s.status as keyof typeof SHIPMENT] ?? humanise(s.status)}</Tag>}
                <OwnerDue label={`Shipment ${s.from_place ?? ""}`.trim()} owner={s.owner} due={s.due_date} open={!SHIPMENT_CLOSED.includes(s.status)} editable={data.can_edit} busy={busy} team={team} onChange={(fields) => void change(() => eventLogisticsChangeShipment(eventId, s.id, fields))} />
              </li>
            ))}
          </ul>
        ) : <EmptyState title="No shipments yet" />}
        {data.can_edit ? (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); void change(() => eventLogisticsAddShipment(eventId, { from_place: from || null, to_place: to || null, carrier: carrier || null, return_label: back, ...(owner ? { owner_id: owner } : {}), ...(due ? { due_date: due } : {}), ...costBody(cost) })).then(() => { setFrom(""); setTo(""); setCarrier(""); setCost(emptyCost()); setOwner(""); setDue(""); }); }}>
            <Input aria-label="Ship from" placeholder="From" className="w-36" value={from} onChange={(e) => setFrom(e.target.value)} />
            <Input aria-label="Ship to" placeholder="To" className="w-36" value={to} onChange={(e) => setTo(e.target.value)} />
            <Input aria-label="Carrier" placeholder="Carrier" className="w-32" value={carrier} onChange={(e) => setCarrier(e.target.value)} />
            <CostFields label="Shipping" value={cost} onChange={setCost} />
            <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={back} onChange={(e) => setBack(e.target.checked)} /> Return label</label>
            <div className="flex w-full flex-col gap-2 sm:flex-row sm:[&>*]:flex-1">
              <Field label="Owner">
                <Select aria-label="Shipment owner" value={owner} onChange={(e) => setOwner(e.target.value)}>
                  {optionsWith(owner, { "": "No owner", ...Object.fromEntries(team.map((m) => [m.id, m.name])) }).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
                </Select>
              </Field>
              <Field label="Due date"><Input type="date" aria-label="Shipment due date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
            </div>
            <Button type="submit" size="sm" disabled={busy || !(from || to)}>Add shipment</Button>
          </form>
        ) : null}
    </Panel>
  );
}

/** Goodies taken from the inventory for this event, and the shipments that get the booth there and back. The inventory itself is on the Events page, Setup tab. */
export function GoodiesAndShipments({ eventId }: { eventId: string }) {
  const { data, query } = useLogistics(eventId);
  if (query.isLoading) return <Skeleton className="h-40" />;
  if (!data) return null;
  return (
    <div className="flex flex-col gap-4">
      <Goodies eventId={eventId} />
      <Shipments eventId={eventId} />
    </div>
  );
}
