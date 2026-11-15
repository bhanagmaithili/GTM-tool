import { useEventDetail } from "@/shared/api/generated/events/events";

import { BoothSchedule, EventAccountsTable, PassesPanel } from "./index";

/** The event page's Accounts tab: the account list by owner and standing, the booth schedule and the passes. */
export function AccountsTab({ eventId }: { eventId: string }) {
  const canEdit = useEventDetail(eventId).data?.can_edit ?? false;
  return (
    <div className="flex flex-col gap-4">
      <EventAccountsTable eventId={eventId} />
      <div className="grid gap-4 lg:grid-cols-2">
        <BoothSchedule eventId={eventId} />
        <PassesPanel eventId={eventId} canEdit={canEdit} />
      </div>
    </div>
  );
}
