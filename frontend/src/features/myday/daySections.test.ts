import { describe, expect, it, vi } from "vitest";

import { daySections, type DayFacts } from "./daySections";
import { itemsIn, itemsInEntry, verbCounts } from "./queue/count";
import { groupQueue } from "./queue/group";
import type { QueueItem } from "./queue/types";

const FACTS: DayFacts = { team: false, inbound: null, wentOut: null, engage: 0, verbs: { approve: 0, decide: 0, do: 0 }, queueTab: "all", toFix: 0, meetings: 0, plan: false, sourcing: false, catchUp: 0, foldedTeam: false };
const act = { pickTab: vi.fn(), showFixes: () => "handled" as const };
const shown = (facts: Partial<DayFacts>) => daySections({ ...FACTS, ...facts }, act).filter((section) => section.count == null || section.count > 0);

const item = (kind: string, source: unknown, extra: Partial<QueueItem> = {}) => ({ id: `${kind}:${Math.random()}`, kind, verb: "do", bucket: 3, dueAt: null, overdue: false, source, ...extra }) as unknown as QueueItem;

describe("what the queue counts", () => {
  it("counts things: a row that says six is six, and so is a group of six", () => {
    expect(itemsIn(item("deal_drafts", { count: 6 }))).toBe(6);
    expect(itemsIn(item("research", { total: 14, motions: [], resubmitted: 0 }))).toBe(14);
    expect(itemsIn(item("backlog", { unassigned: 9, thin: 2 }))).toBe(9);
    expect(itemsIn(item("to_fix", { key: "k", title: "t", to: "/x", action: "Fix", count: 23 }))).toBe(23);
    expect(itemsIn(item("to_fix", { key: "k", title: "t", to: "/x", action: "Fix" }))).toBe(1);
    expect(itemsIn(item("no_campaign", { workspace: "sales", none_yet: 30, not_enrolled: 7 }))).toBe(37);
    expect(itemsIn(item("task", {}))).toBe(1);
    expect(itemsIn(item("fit_account", { company_id: "c" }))).toBe(1);
    const closeDates = Array.from({ length: 6 }, (_, at) => item("close_date", { id: at }, { groupKey: "close_dates" }));
    const entries = groupQueue(closeDates);
    expect(entries).toHaveLength(1);
    expect(itemsInEntry(entries[0])).toBe(6);
  });

  it("gives each tab the things under it, and all of them together", () => {
    const entries = groupQueue([item("deal_drafts", { count: 4 }, { verb: "approve" }), item("reply", {}, { verb: "decide" }), item("task", {}), item("task", {})]);
    expect(verbCounts(entries)).toEqual({ all: 7, approve: 4, decide: 1, do: 2 });
  });
});

describe("the sections of a day", () => {
  it("shows only what has something in it, in the page's order", () => {
    const labels = shown({ verbs: { approve: 2, decide: 0, do: 31 }, engage: 12, meetings: 2, plan: true, wentOut: { needsYou: 0, waiting: 1 } }).map((section) => section.label);
    expect(labels).toEqual(["What went out", "LinkedIn", "Approve", "Do", "Today", "Plan"]);
  });

  it("an admin's day has the team, sourcing and the fixes; an AE's has neither", () => {
    expect(shown({ team: true, sourcing: true, toFix: 37, verbs: { approve: 9, decide: 2, do: 8 } }).map((section) => section.label)).toEqual(["The team", "Approve", "Decide", "Do", "To fix", "Sourcing"]);
    expect(shown({ plan: true, meetings: 3, verbs: { approve: 4, decide: 7, do: 16 } }).map((section) => section.label)).toEqual(["Approve", "Decide", "Do", "Today", "Plan"]);
  });

  it("What went out counts what needs them, else what is waiting, and is urgent only when something needs them", () => {
    const [needs] = shown({ wentOut: { needsYou: 2, waiting: 5 } });
    expect(needs).toMatchObject({ label: "What went out", count: 2, urgent: true });
    const [waiting] = shown({ wentOut: { needsYou: 0, waiting: 5 } });
    expect(waiting).toMatchObject({ count: 5, urgent: false });
  });

  it("Approve, Decide and Do share the queue, and the open tab is the one in view", () => {
    const tabs = shown({ verbs: { approve: 1, decide: 1, do: 1 }, queueTab: "decide" }).filter((section) => section.anchor === "myday-queue");
    expect(tabs.map((section) => [section.label, section.current])).toEqual([["Approve", false], ["Decide", true], ["Do", false]]);
    tabs[0].onSelect?.();
    expect(act.pickTab).toHaveBeenCalledWith("approve");
  });
});
