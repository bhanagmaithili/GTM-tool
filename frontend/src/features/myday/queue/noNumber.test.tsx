import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { MyDay, TaskItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { buildQueue, dialList, noNumberList } from "./buildQueue";
import type { RowContext } from "./kinds/shared";
import { Queue } from "./Queue";

const who = vi.hoisted(() => ({ canLookUp: true }));
vi.mock("@/shared/session/canLookUp", () => ({ useCanLookUp: () => who.canLookUp }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => useState<T>(fallback) }));

const NOW = new Date("2026-11-02T15:00:00Z");
const day = (tasks: TaskItem[]): MyDay =>
  ({ catch_up: { tasks: 0, followups: 0, oldest: null }, close_dates: [], counts: { overdue: 0, due_today: 0, meetings: 0, upcoming_week: 0 }, date: "2026-11-02", deals: [], first_meetings: [], followups: [], inbox: [], meetings: [], new_leads: [], person: { id: "me", name: "Alex Rep" }, replies: [], suggestions: [], tasks, to_close: [], to_link: [] }) as unknown as MyDay;
const callStep = (id: string, phone: string | null): TaskItem =>
  ({ id, title: `Call ${id}`, status: "open", kind: "sequence", due_at: "2026-11-02T20:00:00Z", record: null, prospect: { id: `p${id}`, name: `Person ${id}`, phone, email: null, linkedin_url: null }, step: { type: "call", sequence_id: `s${id}`, sequence_name: "Campaign", number: 1, total: 3 }, recommended_action: null, can_manage: true, can_delete: false }) as unknown as TaskItem;

describe("call steps with no number on My day", () => {
  const items = buildQueue({ day: day([callStep("1", "+15125550100"), callStep("2", null), callStep("3", null)]) }, "sdr", NOW);

  it("leaves them out of Start calling and lists them for Re-enrich", () => {
    expect(dialList(items, NOW).map((dial) => dial.prospectId)).toEqual(["p1"]);
    expect(noNumberList(items)).toEqual([
      { id: "p2", name: "Person 2" },
      { id: "p3", name: "Person 3" },
    ]);
  });

  it.each([[true], [false]])("offers an admin Re-enrich on the row instead of Call, and tells a rep an admin can look it up (admin: %s)", (admin) => {
    who.canLookUp = admin;
    const ctx = { now: NOW, canAct: true, morningHour: 9, actions: {}, channelLabel: () => "" } as unknown as RowContext;
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <TooltipProvider>
            <Queue items={items} ctx={ctx} tasksHref="/tasks" nowHoldsInk={false} onHelp={() => {}} onMoved={() => {}} moved={false} />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const rows = within(screen.getByRole("list", { name: /queue$/ })).getAllByRole("listitem");
    const withNumber = rows.find((row) => row.textContent?.includes("Person 1"))!;
    const without = rows.find((row) => row.textContent?.includes("Person 2"))!;
    expect(within(withNumber).getByRole("button", { name: /^Call$/ })).toBeInTheDocument();
    expect(within(without).queryByRole("button", { name: /^Call$/ })).toBeNull();
    expect(within(without).queryAllByRole("button", { name: /Re-enrich/ })).toHaveLength(admin ? 1 : 0);
    expect(within(without).queryAllByText("No number on file")).toHaveLength(admin ? 0 : 1);
    expect(within(without).queryAllByText("An admin can look it up.")).toHaveLength(admin ? 0 : 1);
  });
});
