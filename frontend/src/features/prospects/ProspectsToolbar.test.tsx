import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ProspectsToolbar } from "./ProspectsToolbar";
import type { ProspectListState } from "./useProspectListState";

vi.mock("@/features/marketing/useChannels", () => ({ useMarketingChannels: () => [{ value: "events", label: "Events", flags: { needs_event: true } }, { value: "linkedin_ads", label: "LinkedIn Ads", flags: {}, items: [] }] }));

const update = vi.fn();
const state = (fields: Partial<ProspectListState> = {}) => ({ q: "", origin: "", channel: [], event: [], status: [], role: [], ae: [], sdr: [], call: [], account_status: [], prospect_status: [], email: [], linkedin: [], sequence: [], phone: "", followup: "", calls: "", ...fields }) as unknown as ProspectListState;

function show(fields: Partial<ProspectListState> = {}, marketing = false) {
  render(
    <TooltipProvider>
      <ProspectsToolbar state={state(fields)} update={update} reset={vi.fn()} hasFilters={false} options={{ events: ["Technavik 2.0"] } as never} team={[]} marketing={marketing} view={undefined} />
    </TooltipProvider>,
  );
}

const chip = (name: RegExp) => screen.getByRole("button", { name });
const inRow = (name: string) => screen.queryAllByRole("button", { name: new RegExp(`^${name}`) }).length > 0;

describe("the Origin filter", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("is in sight for everyone, with Channel and Event left under More on the usual list", () => {
    show();
    expect(chip(/^Origin/)).toBeInTheDocument();
    expect(inRow("Channel")).toBe(false);
    expect(inRow("Event")).toBe(false);
  });

  it("shows the channel and event as a second level once it's on Marketing or All", () => {
    show({ origin: "marketing" });
    expect(inRow("Channel")).toBe(true);
    expect(inRow("Event")).toBe(true);
  });

  it("offers Sales, Marketing and All", () => {
    show();
    fireEvent.click(chip(/^Origin/));
    for (const name of ["Sales", "Marketing", "All"]) expect(screen.getByText(name)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Marketing"));
    expect(update).toHaveBeenCalledWith({ origin: "marketing" });
  });

  it("moves to Marketing when a channel is picked from the usual list, so nobody assigned is missed", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /^More/ }));
    fireEvent.click(chip(/^Channel/));
    fireEvent.click(screen.getByText("LinkedIn Ads"));
    expect(update).toHaveBeenCalledWith({ channel: ["linkedin_ads"], origin: "marketing" });
  });

  it("leaves Origin alone when it's already set", () => {
    show({ origin: "all" });
    fireEvent.click(chip(/^Channel/));
    fireEvent.click(screen.getByText("LinkedIn Ads"));
    expect(update).toHaveBeenCalledWith({ channel: ["linkedin_ads"] });
  });

  it("moves to Marketing for an event, but not for No event", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /^More/ }));
    fireEvent.click(chip(/^Event/));
    fireEvent.click(screen.getByText("No event"));
    expect(update).toHaveBeenLastCalledWith({ event: ["__empty__"] });
    fireEvent.click(screen.getByText("Technavik 2.0"));
    expect(update).toHaveBeenCalledWith(expect.objectContaining({ origin: "marketing" }));
  });
});
