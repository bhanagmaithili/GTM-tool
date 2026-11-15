import { BoothChecklist, GoodiesAndShipments, OnsiteChecks, PromotionList, TravelGrid } from "./index";

/** The event page's Logistics tab: travel, booth checklist, goodies and shipments, promotion and on-site tests. */
export function LogisticsTab({ eventId }: { eventId: string }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <TravelGrid eventId={eventId} />
      <BoothChecklist eventId={eventId} />
      <GoodiesAndShipments eventId={eventId} />
      <PromotionList eventId={eventId} />
      <OnsiteChecks eventId={eventId} />
    </div>
  );
}
