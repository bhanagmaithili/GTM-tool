import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChecklistItemView } from "@/shared/api/generated/model";
import { ChecklistPanel } from "./ChecklistPanel";
import { FitSection } from "./FitSection";
import { SlotButton } from "./SlotRun";
import { NOT_SET_UP } from "./slotHooks";
import { suggestionText } from "./suggestionText";

const api = vi.hoisted(() => ({
  slots: [] as { slot: string; ready: boolean }[],
  change: vi.fn(),
  add: vi.fn(),
  tailor: vi.fn(),
  score: vi.fn(),
  suggestions: { status: "none", items: [] } as unknown,
  fit: { scored: true, summary: { accounts: 120 }, running: false } as unknown,
  research: { event_id: "e1", exists: true, running: false } as unknown,
  can: ["manage_sourcing"],
}));
vi.mock("@/shared/api/generated/events/events", () => ({
  changeEventChecklistItem: api.change, commentOnEventChecklistItem: vi.fn(), generateEventChecklist: vi.fn(), addEventChecklistItem: api.add, tailorEventChecklist: api.tailor,
  getEventChecklistSuggestionsQueryKey: (id: string) => ["suggestions", id],
  useEventChecklistSuggestions: () => ({ data: api.suggestions }),
  useGetEventSlotStatus: () => ({ data: api.slots, isError: false }),
  useGetEventFitResearch: () => ({ data: api.research, isError: false }), getGetEventFitResearchQueryKey: (id: string) => ["fit-research", id], runEventFitCheck: vi.fn(),
}));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({ getGetEventFitQueryKey: (id: string) => ["fit", id], scoreEventFit: api.score, useGetEventFit: () => ({ data: api.fit }) }));
vi.mock("@/shared/session/me", () => ({ useCan: (capability: string) => api.can.includes(capability), useMe: () => ({ data: null }) }));
vi.mock("./AddChecklistItemForm", () => ({ AddChecklistItemForm: () => null }));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
const item = (id: string, status: string) => ({ id, label: `Task ${id}`, status, bucket: status === "done" || status === "not_needed" ? "done" : "due", stage: "Confirmed", required: false, owner_kind: "marketing", history: [] }) as unknown as ChecklistItemView;

beforeEach(() => {
  api.slots = [];
  api.suggestions = { status: "none", items: [] };
  api.fit = { scored: true, summary: { accounts: 120 }, running: false };
  api.can = ["manage_sourcing"];
  for (const fn of [api.change, api.add, api.tailor, api.score]) fn.mockReset().mockResolvedValue({ run_id: "r1" });
});
afterEach(cleanup);

describe("a slot button", () => {
  it("is off with the reason beside it while the agent is not set up, and cannot run", () => {
    api.slots = [{ slot: "events.fit_score", ready: false }];
    wrap(<SlotButton slot="events.fit_score" run={api.score} refresh={vi.fn()}>Run fit score</SlotButton>);
    const button = screen.getByRole("button", { name: "Run fit score" });
    expect(button).toBeDisabled();
    expect(screen.getByText(NOT_SET_UP)).toBeVisible();
    expect(button).toHaveAccessibleDescription(NOT_SET_UP);
    fireEvent.click(button);
    expect(api.score).not.toHaveBeenCalled();
  });

  it("runs the endpoint once it is set up, with no reason showing", async () => {
    api.slots = [{ slot: "events.fit_score", ready: true }];
    const refresh = vi.fn();
    wrap(<SlotButton slot="events.fit_score" run={api.score} refresh={refresh}>Run fit score</SlotButton>);
    expect(screen.queryByText(NOT_SET_UP)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Run fit score" }));
    await waitFor(() => expect(api.score).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(refresh).toHaveBeenCalled());
  });
});

describe("the fit section", () => {
  it("hides the retired earlier score, shows Re-run, and is disabled while the check runs", () => {
    api.slots = [{ slot: "events.fit_research", ready: true }];
    api.research = { event_id: "e1", exists: true, running: true, verdict: "go", gates: [], evidence_mix: {}, companies: [], sources: [] };
    wrap(<FitSection eventId="e1" />);
    expect(screen.queryByText("Accounts:")).toBeNull();
    expect(screen.getByRole("button", { name: "Re-run" })).toBeDisabled();
  });

  it("hides the button from someone who cannot run Studio jobs", () => {
    api.can = [];
    wrap(<FitSection eventId="e1" />);
    expect(screen.queryByRole("button", { name: /Run fit check|Re-run/ })).toBeNull();
  });
});

describe("the checklist", () => {
  it("marks a row Not needed from its button, and offers it only on rows still open", () => {
    wrap(<ChecklistPanel eventId="e1" canEdit items={[item("a", "pending"), item("b", "done"), item("c", "not_needed")]} onChange={() => undefined} />);
    expect(screen.getAllByRole("button", { name: /as not needed/ })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Mark Task a as not needed" }));
    expect(api.change).toHaveBeenCalledWith("e1", "a", { status: "not_needed" });
    expect(screen.getByText(/Rows can't be deleted/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /delete|remove/i })).toBeNull();
  });

  it("has no Not needed button for someone who cannot edit", () => {
    wrap(<ChecklistPanel eventId="e1" canEdit={false} items={[item("a", "pending")]} onChange={() => undefined} />);
    expect(screen.queryByRole("button", { name: /not needed/i })).toBeNull();
    expect(screen.queryByRole("button", { name: "Tailor with agent" })).toBeNull();
  });

  it("Tailor with agent is off with the reason until the agent is set up, then asks", async () => {
    wrap(<ChecklistPanel eventId="e1" canEdit items={[item("a", "pending")]} onChange={() => undefined} />);
    expect(screen.getByRole("button", { name: "Tailor with agent" })).toBeDisabled();
    expect(screen.getByText(NOT_SET_UP)).toBeVisible();
    cleanup();
    api.slots = [{ slot: "events.checklist", ready: true }];
    wrap(<ChecklistPanel eventId="e1" canEdit items={[item("a", "pending")]} onChange={() => undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "Tailor with agent" }));
    await waitFor(() => expect(api.tailor).toHaveBeenCalledWith("e1"));
  });

  it("shows suggested rows and adds one only when a person presses Add", async () => {
    api.suggestions = { status: "succeeded", items: [{ key: "badges", stage: "Confirmed", title: "Print badges", required: true, due_date: "2026-11-27" }] };
    wrap(<ChecklistPanel eventId="e1" canEdit items={[item("a", "pending")]} onChange={() => undefined} />);
    expect(screen.getByText("Print badges")).toBeVisible();
    expect(screen.getByText("Nothing is added until you add it.")).toBeVisible();
    expect(api.add).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Add to checklist" }));
    await waitFor(() => expect(api.add).toHaveBeenCalledWith("e1", { stage: "Confirmed", label: "Print badges", required: true, due_date: "2026-11-27" }));
  });
});

describe("suggestionText", () => {
  it("names the suggestion and lists the rest as labelled lines, never raw JSON", () => {
    expect(suggestionText({ company_name: "Acme", company_id: "x", reason: "owner works it", score: 80, nested: { a: 1 } })).toEqual({ name: "Acme", detail: "Reason: owner works it · Score: 80 · Nested: A 1" });
    expect(suggestionText({})).toEqual({ name: "Suggestion", detail: "" });
  });
});
