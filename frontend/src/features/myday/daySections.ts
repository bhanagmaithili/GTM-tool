import type { NavSection } from "@/shared/ui";
import type { Tab } from "./queue/Queue";

export interface DayFacts {
  /** The Head of Sales' and owners' team block, and the marketing lead's inbound block (its waiting count). */
  team: boolean;
  inbound: number | null;
  wentOut: { needsYou: number; waiting: number } | null;
  engage: number;
  /** Things in the queue, by what is asked of the person (never rows: six close dates are six). */
  verbs: { approve: number; decide: number; do: number };
  queueTab: Tab;
  toFix: number;
  meetings: number;
  plan: boolean;
  sourcing: boolean;
  catchUp: number;
  /** The collapsed "The team" under the queue, for someone who sees the team without it being their day. */
  foldedTeam: boolean;
}

export interface DayActions {
  pickTab: (tab: Tab) => void;
  /** Show Do and bring the first thing to fix (a to-fix row, or a Not a fit account still in a campaign) into view. */
  showFixes: () => "handled";
}

/** The sections of someone's day that have something in them, in the order the page shows them. */
export function daySections(facts: DayFacts, act: DayActions): NavSection[] {
  const tab = (key: Exclude<Tab, "all">, label: string): NavSection => ({
    key,
    label,
    count: facts.verbs[key],
    anchor: "myday-queue",
    // With every tab showing, none of the three is the one in view.
    current: facts.queueTab === key,
    onSelect: () => act.pickTab(key),
  });
  const sections: NavSection[] = [
    ...(facts.team ? [{ key: "team", label: "The team", anchor: "myday-team" }] : []),
    ...(facts.inbound != null ? [{ key: "inbound", label: "Inbound waiting", count: facts.inbound, anchor: "myday-inbound" }] : []),
    ...(facts.wentOut ? [{ key: "went-out", label: "What went out", count: facts.wentOut.needsYou || facts.wentOut.waiting, urgent: facts.wentOut.needsYou > 0, anchor: "what-went-out" }] : []),
    { key: "engage", label: "LinkedIn", count: facts.engage, anchor: "myday-engage" },
    tab("approve", "Approve"),
    tab("decide", "Decide"),
    tab("do", "Do"),
    { key: "fix", label: "To fix", count: facts.toFix, anchor: "myday-queue", current: false, onSelect: act.showFixes },
    { key: "today", label: "Today", count: facts.meetings, anchor: "myday-today" },
    ...(facts.plan ? [{ key: "plan", label: "Plan", anchor: "myday-plan" }] : []),
    ...(facts.sourcing ? [{ key: "sourcing", label: "Sourcing", anchor: "myday-sourcing" }] : []),
    { key: "catch-up", label: "Catch up", count: facts.catchUp, anchor: "myday-catch-up" },
    ...(facts.foldedTeam ? [{ key: "folded-team", label: "The team", anchor: "myday-folded-team" }] : []),
  ];
  return sections;
}
