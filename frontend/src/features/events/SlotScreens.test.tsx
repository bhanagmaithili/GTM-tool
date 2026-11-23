import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BriefPackSection } from "./BriefPackSection";
import { PassesPanel } from "./accounts/PassesPanel";
import { DebriefPanel } from "./during/DebriefPanel";
import { Goodies } from "./logistics/GoodiesAndShipments";

const api = vi.hoisted(() => ({
  slots: [] as { slot: string; ready: boolean }[],
  suggest: vi.fn(),
  brief: vi.fn(),
  goodies: vi.fn(),
  debrief: vi.fn(),
  can: ["manage_sourcing"],
  drafts: [] as unknown[],
  suggestion: undefined as unknown,
}));
vi.mock("@/shared/api/generated/events/events", () => ({ useGetEventSlotStatus: () => ({ data: api.slots, isError: false }) }));
vi.mock("@/shared/session/me", () => ({ useCan: (c: string) => api.can.includes(c), useMe: () => ({ data: null }) }));
vi.mock("@/shared/api/generated/event-passes/event-passes", () => ({
  useListEventPasses: () => ({ data: { event_id: "e1", included: 2, used: 0, left: 2, items: [], can_nominate: false, can_arrange: false, can_set_included: false, suggestions: [{ company_name: "Acme", reason: "Past sponsor", score: 9 }] }, isLoading: false, isError: false }),
  getListEventPassesQueryKey: () => ["passes"], suggestEventPasses: api.suggest,
  approveEventPass: vi.fn(), arrangeEventPass: vi.fn(), confirmEventPass: vi.fn(), declineEventPass: vi.fn(), nominateEventPass: vi.fn(), setEventPassesIncluded: vi.fn(),
}));
vi.mock("@/shared/api/generated/events-during/events-during", () => ({ getBriefPackDraftsQueryKey: () => ["drafts"], runBriefPack: api.brief, useBriefPackDrafts: () => ({ data: api.drafts }) }));
vi.mock("@/shared/api/generated/event-logistics/event-logistics", () => ({
  useEventLogisticsReadLogistics: () => ({ data: { can_edit: true, travellers: [{ id: "t1", user: { id: "u1", name: "Ada" } }], goodies: [], summary: {} }, isLoading: false }),
  getEventLogisticsReadLogisticsQueryKey: () => ["logistics"], useEventGoodsListGoodiesInventory: () => ({ data: [] }), getEventGoodsListGoodiesInventoryQueryKey: () => ["stock"],
  eventLogisticsAskForGoodiesSuggestion: api.goodies, getEventLogisticsGoodiesSuggestionQueryKey: () => ["suggestion"], useEventLogisticsGoodiesSuggestion: () => ({ data: api.suggestion }),
  eventLogisticsAllocateGoodies: vi.fn(), eventLogisticsChangeAllocation: vi.fn(), eventLogisticsRemoveAllocation: vi.fn(), eventGoodsAddGoodiesItem: vi.fn(), eventGoodsChangeGoodiesItem: vi.fn(), eventGoodsListGoodiesInventory: vi.fn(),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("./during/api", () => ({
  useDebrief: () => ({ data: { event_id: "e1", leads: [{ lead_id: "l1", name: "Cy Foe", status: "pending", rating: "hot", outcome: null, next_step: null, next_step_due: null }], counts: { total: 1 }, agent_ready: true }, isLoading: false, isError: false, refetch: vi.fn() }),
  useEditLead: () => ({ mutate: vi.fn(), isPending: false }), useDecideSuggestion: () => ({ mutate: vi.fn() }), useLogTouch: () => ({ mutate: vi.fn() }),
  useRunDebrief: () => ({ mutateAsync: api.debrief }),
}));

const wrap = (node: ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider></MemoryRouter>);
beforeEach(() => {
  api.slots = [];
  api.can = ["manage_sourcing"];
  api.drafts = [];
  api.suggestion = undefined;
  for (const fn of [api.suggest, api.brief, api.goodies, api.debrief]) fn.mockReset().mockResolvedValue({ run_id: "r1" });
});
afterEach(cleanup);

describe("every slot button is off with the reason until its agent is set up", () => {
  it("passes: Suggest who gets a pass, with the suggestions shown for reference", async () => {
    wrap(<PassesPanel eventId="e1" />);
    expect(screen.getByRole("button", { name: "Suggest who gets a pass" })).toBeDisabled();
    expect(screen.getByText("Agent not set up")).toBeVisible();
    expect(screen.getByText("Acme")).toBeVisible();
    expect(screen.getByText(/Reason: Past sponsor · Score: 9/)).toBeVisible();
    cleanup();
    api.slots = [{ slot: "events.pass_suggestions", ready: true }];
    wrap(<PassesPanel eventId="e1" />);
    fireEvent.click(screen.getByRole("button", { name: "Suggest who gets a pass" }));
    await waitFor(() => expect(api.suggest).toHaveBeenCalledWith("e1"));
  });

  it("brief pack: Make brief pack for a traveller, and the drafts are read here, not sent", async () => {
    api.slots = [{ slot: "events.brief_pack", ready: true }];
    api.drafts = [{ id: "d1", title: "Brief pack: Summit for Ada", traveller_name: "Ada", status: "draft", created_at: "2026-11-16T10:00:00Z", sections: [{ title: "Schedule", body: "Day one" }] }];
    wrap(<BriefPackSection eventId="e1" />);
    fireEvent.change(screen.getByLabelText("Traveller for the brief pack"), { target: { value: "u1" } });
    fireEvent.click(screen.getByRole("button", { name: "Make brief pack" }));
    await waitFor(() => expect(api.brief).toHaveBeenCalledWith("e1", { traveller_id: "u1" }));
    expect(screen.getByText("Draft: not sent")).toBeVisible();
    expect(screen.getByText("Schedule")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Logistics" })).toHaveAttribute("href", "/events/e1?tab=logistics");
  });

  it("goodies: Suggest quantities is off, and a suggestion shows without allocating anything", () => {
    api.suggestion = { status: "succeeded", items: [{ item: "Notebook", qty: 40 }], premium_gifts: [] };
    wrap(<Goodies eventId="e1" />);
    expect(screen.getByRole("button", { name: "Suggest quantities" })).toBeDisabled();
    expect(screen.getByText("Agent not set up")).toBeVisible();
    expect(screen.getByText("Notebook")).toBeVisible();
    expect(screen.getByText(/nothing is allocated from it/i)).toBeVisible();
  });

  it("debrief: Run debrief sends the day and the transcript", async () => {
    api.slots = [{ slot: "events.debrief", ready: true }];
    wrap(<DebriefPanel eventId="e1" />);
    fireEvent.change(screen.getByLabelText("Day (optional)"), { target: { value: "2026-12-02" } });
    fireEvent.change(screen.getByLabelText("Transcript or notes for the debrief"), { target: { value: "Cy wants a demo" } });
    fireEvent.click(screen.getByRole("button", { name: "Run debrief" }));
    await waitFor(() => expect(api.debrief).toHaveBeenCalledWith({ day: "2026-12-02", transcript: "Cy wants a demo" }));
  });
});
