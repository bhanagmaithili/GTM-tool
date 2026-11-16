import { useState } from "react";

import { useListEventAccounts } from "@/shared/api/generated/event-accounts/event-accounts";
import { Badge } from "@/shared/ui";

import { BoothSchedule, EventAccountsTable, PassesPanel } from "./index";
import { ReviewQueue } from "./ReviewQueue";

type View = "list" | "pending" | "ignored";

/** The event page's Accounts tab: the account list by owner and standing, the review queue (To review, Ignored), the booth schedule and the passes. */
export function AccountsTab({ eventId }: { eventId: string }) {
  const [view, setView] = useState<View>("list");
  const { data } = useListEventAccounts(eventId);
  const pending = data?.pending_review ?? 0;
  const ignored = data?.ignored ?? 0;
  const tabs: { key: View; label: string; count: number | null; tour: string }[] = [
    { key: "list", label: "Event list", count: data?.total ?? null, tour: "event-list-tab" },
    { key: "pending", label: "To review", count: pending, tour: "event-review-tab" },
    ...(ignored ? [{ key: "ignored" as const, label: "Ignored", count: ignored, tour: "event-ignored-tab" }] : []),
  ];
  return (
    <div className="flex flex-col gap-4">
      <div role="tablist" aria-label="Accounts view" className="flex flex-wrap items-center gap-2">
        {tabs.map((tab) => (
          <button key={tab.key} type="button" role="tab" aria-selected={view === tab.key} onClick={() => setView(tab.key)} data-tour={tab.tour}>
            <Badge tone={view === tab.key ? "info" : tab.key === "pending" && tab.count ? "warning" : "neutral"}>
              {tab.label}
              {tab.count !== null ? ` ${tab.count}` : ""}
            </Badge>
          </button>
        ))}
      </div>
      {view === "list" ? <EventAccountsTable eventId={eventId} /> : <ReviewQueue eventId={eventId} state={view} />}
      <div className="grid gap-4 lg:grid-cols-2">
        <BoothSchedule eventId={eventId} />
        <PassesPanel eventId={eventId} />
      </div>
    </div>
  );
}
