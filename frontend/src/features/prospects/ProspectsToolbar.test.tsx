import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ProspectsToolbar } from "./ProspectsToolbar";
import type { ProspectListState } from "./useProspectListState";

vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useGetSearchTerms: () => ({ data: undefined }) }));
vi.mock("@/features/marketing/useChannels", () => ({ useMarketingChannels: () => [{ value: "events", label: "Events", flags: { needs_event: true } }, { value: "linkedin_ads", label: "LinkedIn Ads", flags: {}, items: [] }] }));
vi.mock("@/features/tags/TagFilter", () => ({ TagFilter: () => null }));
vi.mock("@/features/people/DesignationFilter", () => ({ DesignationFilter: () => null }));

const update = vi.fn();
const state = (fields: Partial<ProspectListState> = {}) => ({ q: "", origin: "", channel: [], event: [], zone: [], working_now: false, status: [], role: [], ae: [], sdr: [], call: [], account_status: [], account_motion: [], prospect_status: [], email: [], linkedin: [], sequence: [], phone: "", followup: "", calls: "", ...fields }) as unknown as ProspectListState;

const ZONES = [{ region: "us_eastern", label: "US Eastern", count: 12 }, { region: "india", label: "India", count: 3 }, { region: "unknown", label: "Unknown", count: 40 }];

function show(fields: Partial<ProspectListState> = {}, marketing = false) {
  render(
    <TooltipProvider>
      <ProspectsToolbar state={state(fields)} update={update} reset={vi.fn()} hasFilters={false} options={{ events: ["Technavik 2.0"] } as never} team={[]} marketing={marketing} view={undefined} zones={ZONES} />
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

describe("the Time zone filter", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("lists each group with how many are in it", () => {
    show();
    fireEvent.click(chip(/^Time zone/));
    expect(screen.getByText("US Eastern (12)")).toBeInTheDocument();
    fireEvent.click(screen.getByText("India (3)"));
    expect(update).toHaveBeenCalledWith({ zone: ["india"] });
  });

  it("has Working hours now and Unknown time zone beside it", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Working hours now" }));
    expect(update).toHaveBeenCalledWith({ working_now: true });
    fireEvent.click(screen.getByRole("button", { name: "Unknown time zone" }));
    expect(update).toHaveBeenCalledWith({ zone: ["unknown"] });
  });

  it("shows when they're on, and turns off again", () => {
    show({ working_now: true, zone: ["unknown"] });
    expect(screen.getByRole("button", { name: "Working hours now" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Unknown time zone" }));
    expect(update).toHaveBeenCalledWith({ zone: [] });
  });
});
