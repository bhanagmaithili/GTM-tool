import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealCard as Deal, DealOptions } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealCard } from "./DealCard";

vi.mock("@/shared/api/generated/intent/intent", () => ({ resolveIntentAlert: vi.fn(), snoozeIntentAlert: vi.fn(), useGetDealIntentAlert: () => ({ data: null, isLoading: false, error: null }) }));

const options = { stages: [{ id: "demo_done", label: "Demo done", group: "active" }, { id: "cold", label: "Cold", group: "closed" }], stage_rules: [] } as unknown as DealOptions;
const engagement = { state: "cooling", label: "Cooling", reason: "Last heard from them 3 weeks ago", last_rep: null, last_client: null, since_reply: 1, last_touch_at: null, next_meeting: null };
const deal = (fields: Partial<Deal> = {}) =>
  ({ id: "d1", name: "Acme - Beacon", stage: "demo_done", account: { id: "a1", name: "Acme" }, value: 1000, currency: "USD", owner: null, priority: null, close_date: null, days_in_stage: 3, stalled: false, stall_threshold_days: 7, next_step: null, tags: ["Meeting done with the VP, awaiting a reference"], engagement, commit: false, high_intent: false, blinking: false, ...fields }) as unknown as Deal;

function show(card: Deal) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <DealCard deal={card} options={options} now={new Date("2026-11-02T12:00:00Z")} selected={false} onSelect={vi.fn()} onOpen={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the deal card", () => {
  it("shows the one tag on an open deal, and leaves custom tags to the deal's details", () => {
    show(deal());
    expect(screen.getByText("Cooling")).toBeTruthy();
    expect(screen.queryByText(/awaiting a reference/)).toBeNull();
  });

  it("has no tag on a closed deal", () => {
    show(deal({ stage: "cold" }));
    expect(screen.queryByText("Cooling")).toBeNull();
  });

  it("blinks only when the alert is news, in any lane", () => {
    show(deal({ stage: "cold", high_intent: true, blinking: true, high_intent_title: "New VP", high_intent_kind: "buying_signal" }));
    expect(screen.getByRole("button", { name: "High intent: New VP" })).toBeTruthy();
  });

  it("holds still for an alert that isn't news", () => {
    show(deal({ high_intent: true, blinking: false, high_intent_title: "Raised in silent mode" }));
    expect(screen.queryByRole("button", { name: /High intent/ })).toBeNull();
  });
});
