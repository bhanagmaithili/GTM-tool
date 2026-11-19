import type { ReactNode } from "react";

import { EmptyState } from "@/shared/ui";
import { AccountsTab } from "./accounts/AccountsTab";
import { FiresideTab } from "./fireside/FiresideTab";
import { LeadsTab } from "./leads/LeadsTab";
import { LogisticsTab } from "./logistics/LogisticsTab";
import { ResultsTab } from "./results/ResultsTab";

/** The event page's tabs that later phases fill in. A phase registers its panel here; until then the tab says what is coming. */
export type TabSlot = { key: string; label: string; render: (eventId: string) => ReactNode };

const COMING: Record<string, string> = {
  accounts: "The accounts going to this event, grouped by owner and by where they stand with us, will show here.",
  logistics: "Travellers, booth items, goodies and shipments will show here.",
  leads: "Leads captured at the event will show here.",
  results: "What the event cost against what it brought in will show here.",
};

export const TAB_SLOTS: Record<string, TabSlot> = Object.fromEntries(
  Object.entries(COMING).map(([key, text]) => [key, { key, label: key[0].toUpperCase() + key.slice(1), render: () => <EmptyState title="Not built yet" description={text} /> }]),
);

export function registerTab(slot: TabSlot) {
  TAB_SLOTS[slot.key] = slot;
}

registerTab({ key: "logistics", label: "Logistics", render: (eventId) => <LogisticsTab eventId={eventId} /> });
registerTab({ key: "leads", label: "Leads", render: (eventId) => <LeadsTab eventId={eventId} /> });
registerTab({ key: "accounts", label: "Accounts", render: (eventId) => <AccountsTab eventId={eventId} /> });
registerTab({ key: "results", label: "Results", render: (eventId) => <ResultsTab eventId={eventId} /> });
registerTab({ key: "fireside", label: "Fireside", render: (eventId) => <FiresideTab eventId={eventId} /> });
