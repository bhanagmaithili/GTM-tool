import { useState, type ReactNode } from "react";

import { useGetEventBooth, useListEventAccounts } from "@/shared/api/generated/event-accounts/event-accounts";
import { useListEventPasses } from "@/shared/api/generated/event-passes/event-passes";
import { useCan } from "@/shared/session/me";
import { SectionNav, type NavSection } from "@/shared/ui";

import { CollapsibleSection } from "../logistics/Section";
import { BoothSchedule, EventAccountsTable, PassesPanel } from "./index";
import { InvitesPanel } from "./InvitesPanel";
import { NewCompaniesPanel } from "./NewCompaniesPanel";
import { ReviewQueue } from "./ReviewQueue";

const PREFIX = "accounts";
const STORE = "events.accounts.collapsed";
/** Folded until opened the first time: the ignored companies are a rare read. */
const FOLDED_AT_FIRST = ["ignored", "newcos", "invites"];
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

interface SectionDef {
  id: string;
  title: string;
  count?: string;
  done?: string;
  /** The number on the jump bar chip; none for 0. */
  chip?: number;
  urgent?: boolean;
  /** Always on the jump bar: with nothing in it the chip says 0 in its label (the bar hides a chip whose count is 0). */
  zero?: boolean;
  tour: string;
  render: () => ReactNode;
}

function readCollapsed(): string[] {
  try {
    const raw = window.localStorage.getItem(STORE);
    if (raw === null) return FOLDED_AT_FIRST;
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : FOLDED_AT_FIRST;
  } catch {
    return FOLDED_AT_FIRST;
  }
}

/**
 * The event page's Accounts tab: one column of sections (the event list, To review, Ignored, the booth schedule, the passes), each with its title and count and able to
 * fold away, under a jump bar. Add a section to the array and it gets its jump chip, header, count and fold control with no other change.
 */
export function AccountsTab({ eventId }: { eventId: string }) {
  const [collapsed, setCollapsed] = useState<string[]>(readCollapsed);
  const { data } = useListEventAccounts(eventId);
  const { data: booth } = useGetEventBooth(eventId);
  const { data: passes } = useListEventPasses(eventId);
  const mayReadInvites = useCan("manage_event_accounts");
  const pending = data?.pending_review ?? 0;
  const ignored = data?.ignored ?? 0;
  const times = booth?.items.length ?? 0;
  const sections: SectionDef[] = [
    { id: "list", title: "Event list", tour: "event-list-tab", count: data ? plural(data.total, "account") : undefined, done: data?.unowned ? `${data.unowned} with no owner` : undefined, chip: data?.total, render: () => <EventAccountsTable eventId={eventId} /> },
    { id: "pending", title: "To review", tour: "event-review-tab", count: data ? `${pending} waiting` : undefined, chip: pending, urgent: pending > 0, render: () => <ReviewQueue eventId={eventId} state="pending" /> },
    { id: "newcos", title: "New companies", tour: "event-new-companies", render: () => <NewCompaniesPanel eventId={eventId} /> },
    { id: "ignored", title: "Ignored", tour: "event-ignored-tab", count: data ? `${ignored} ignored` : undefined, chip: ignored, zero: true, render: () => <ReviewQueue eventId={eventId} state="ignored" /> },
    { id: "booth", title: "Booth schedule", tour: "event-booth-section", count: booth ? plural(times, "time") : undefined, done: booth?.unconfirmed ? `${booth.unconfirmed} to confirm` : undefined, chip: times, urgent: Boolean(booth?.unconfirmed), render: () => <BoothSchedule eventId={eventId} /> },
    { id: "passes", title: "Passes", tour: "event-passes-section", count: passes ? `${passes.used} of ${passes.included} used` : undefined, chip: passes?.used, render: () => <PassesPanel eventId={eventId} /> },
    // Read only, and only for the people who run the list (the read is refused to everyone else).
    ...(mayReadInvites ? [{ id: "invites", title: "Invites", tour: "event-invites-section", render: () => <InvitesPanel eventId={eventId} /> }] : []),
  ];

  const remember = (next: string[]) => {
    setCollapsed(next);
    try { window.localStorage.setItem(STORE, JSON.stringify(next)); } catch { /* private window: the fold just isn't remembered */ }
  };
  const toggle = (id: string) => remember(collapsed.includes(id) ? collapsed.filter((x) => x !== id) : [...collapsed, id]);
  const nav: NavSection[] = sections.map((section) => ({
    key: section.id,
    label: section.zero && !section.chip ? `${section.title} 0` : section.title,
    count: section.chip || undefined,
    urgent: section.urgent,
    anchor: `${PREFIX}-${section.id}`,
    // A folded section opens when its chip is used, so the jump lands on something to read.
    onSelect: () => { if (collapsed.includes(section.id)) remember(collapsed.filter((x) => x !== section.id)); },
  }));

  return (
    <div className="flex flex-col gap-4">
      <SectionNav sections={nav} label="Accounts sections" className="mx-0! rounded-md border md:mx-0!" />
      {sections.map((section) => (
        <CollapsibleSection key={section.id} id={section.id} idPrefix={PREFIX} headerTour={`${PREFIX}-section-header`} title={section.title} count={section.count} done={section.done} tour={section.tour} open={!collapsed.includes(section.id)} onToggle={() => toggle(section.id)}>
          {section.render()}
        </CollapsibleSection>
      ))}
    </div>
  );
}
