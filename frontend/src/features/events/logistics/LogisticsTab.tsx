import { useState, type ReactNode } from "react";

import { Button } from "@/shared/ui";
import { BoothChecklist, OnsiteChecks, PromotionList, TravelGrid } from "./index";
import { Goodies, GoodiesInventory, Shipments } from "./GoodiesAndShipments";
import { CollapsibleSection } from "./Section";
import { useLogistics } from "./shared";

interface SectionDef {
  id: string;
  title: string;
  count?: string;
  done?: string;
  tour: string;
  render: () => ReactNode;
}

const STORE = "events.logistics.collapsed";
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function readCollapsed(): string[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(STORE) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** The event page's Logistics tab: one column of sections, a jump bar over them, each section able to fold away. */
export function LogisticsTab({ eventId }: { eventId: string }) {
  const { data } = useLogistics(eventId);
  const [collapsed, setCollapsed] = useState<string[]>(readCollapsed);
  const s = data?.summary;
  // Add a section here and it gets its jump link, header, count and fold control with no other change.
  const sections: SectionDef[] = [
    { id: "travel", title: "Travel", tour: "event-travel", count: data ? plural(data.travellers.length, "traveller") : undefined, done: s ? `${s.travel_items_done} of ${s.travel_items_total} items done` : undefined, render: () => <TravelGrid eventId={eventId} /> },
    { id: "booth", title: "Booth", tour: "event-booth", count: s ? plural(s.booth_total, "item") : undefined, done: s ? `${s.booth_decided} of ${s.booth_total} decided` : undefined, render: () => <BoothChecklist eventId={eventId} /> },
    { id: "goodies", title: "Goodies for this event", tour: "event-goodies", count: data ? plural(data.goodies.length, "item") : undefined, done: data ? `${data.goodies.filter((g) => g.given_at).length} of ${data.goodies.length} given` : undefined, render: () => <Goodies eventId={eventId} /> },
    { id: "shipments", title: "Shipments", tour: "event-shipments", count: data ? plural(data.shipments.length, "shipment") : undefined, done: data ? `${data.shipments.filter((x) => x.status === "delivered" || x.status === "returned").length} of ${data.shipments.length} delivered` : undefined, render: () => <Shipments eventId={eventId} /> },
    { id: "inventory", title: "Goodies inventory", tour: "event-inventory", render: () => <GoodiesInventory canEdit={Boolean(data?.can_edit)} /> },
    { id: "promotion", title: "Promotion", tour: "event-promotion", count: s ? plural(s.promotion_total, "item") : undefined, done: s ? `${s.promotion_done} of ${s.promotion_total} done` : undefined, render: () => <PromotionList eventId={eventId} /> },
    { id: "onsite", title: "On-site tools", tour: "event-onsite", count: s ? plural(s.onsite_total, "test") : undefined, done: s ? `${s.onsite_done} of ${s.onsite_total} tested` : undefined, render: () => <OnsiteChecks eventId={eventId} /> },
  ];

  const remember = (next: string[]) => {
    setCollapsed(next);
    try { window.localStorage.setItem(STORE, JSON.stringify(next)); } catch { /* private window: the fold just isn't remembered */ }
  };
  const toggle = (id: string) => remember(collapsed.includes(id) ? collapsed.filter((x) => x !== id) : [...collapsed, id]);
  const jump = (id: string) => {
    if (collapsed.includes(id)) remember(collapsed.filter((x) => x !== id));
    document.getElementById(`logistics-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
    try { window.history.replaceState(window.history.state, "", `#logistics-${id}`); } catch { /* the hash is a nicety */ }
  };

  return (
    <div className="flex flex-col gap-4">
      <nav aria-label="Logistics sections" data-tour="event-logistics-jump" className="sticky top-0 z-10 -mx-1 flex gap-1 overflow-x-auto bg-surface/95 px-1 py-2 backdrop-blur">
        {sections.map((section) => <Button key={section.id} size="sm" variant="ghost" className="shrink-0" onClick={() => jump(section.id)}>{section.title}</Button>)}
      </nav>
      {sections.map((section) => (
        <CollapsibleSection key={section.id} id={section.id} title={section.title} count={section.count} done={section.done} tour={section.tour} open={!collapsed.includes(section.id)} onToggle={() => toggle(section.id)}>
          {section.render()}
        </CollapsibleSection>
      ))}
    </div>
  );
}
