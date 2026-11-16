import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { LeadsTab } from "./LeadsTab";

const api = vi.hoisted(() => ({ result: {} as Record<string, unknown> }));
vi.mock("./api", () => ({ useCapturedLeads: () => api.result }));

const lead = (fields: object) => ({ lead_id: "l1", name: "Cy Foe", company: "Northwind", title: "CCO", status: "pending", rating: "hot", next_step: "Send the demo link", next_step_due: "2026-12-04", outcome: "demo_scheduled", source: "phone", captured_at: "2026-12-01T15:00:00Z", captured_by: "Ada", ...fields });
const show = () => render(<MemoryRouter><LeadsTab eventId="e1" /></MemoryRouter>);

describe("event Leads tab", () => {
  it("lists the captured leads with counts by rating", () => {
    api.result = { data: [lead({}), lead({ lead_id: "l2", name: "Di Ray", rating: "cold", next_step: null, next_step_due: null, outcome: null })], isLoading: false, error: null };
    show();
    expect(screen.getByText("Cy Foe")).toBeInTheDocument();
    expect(screen.getByText("1 hot")).toBeInTheDocument();
    expect(screen.getByText("0 warm")).toBeInTheDocument();
    expect(screen.getByText("1 cold")).toBeInTheDocument();
    expect(screen.getByText("Send the demo link")).toBeInTheDocument();
    expect(screen.getByText("Demo scheduled")).toBeInTheDocument();
    expect(screen.getByText("None yet")).toBeInTheDocument();
    expect(screen.getAllByText("Ada").length).toBe(2);
    expect(screen.getByRole("link", { name: "Open the lead inbox" })).toHaveAttribute("href", "/marketing-inbound");
    expect(screen.queryByRole("button", { name: /save|edit|delete/i })).toBeNull();
  });

  it("says where leads come from when there are none, with a way to Booth capture", () => {
    api.result = { data: [], isLoading: false, error: null };
    show();
    expect(screen.getByText("Leads captured at the booth appear here.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Booth capture" })).toHaveAttribute("href", "/events/during");
  });

  it("copes with a lead that has no rating, company or capturer", () => {
    api.result = { data: [lead({ rating: null, company: null, captured_by: null, captured_at: null })], isLoading: false, error: null };
    show();
    expect(screen.getByText("1 unrated")).toBeInTheDocument();
    expect(screen.getByText("Not given")).toBeInTheDocument();
  });

  it("shows an error state with retry, not 'No leads yet', when the request fails", () => {
    api.result = { data: undefined, isLoading: false, error: new Error("x"), refetch: vi.fn() };
    show();
    expect(screen.getByText("Couldn't load the leads. Try again.")).toBeInTheDocument();
    expect(screen.queryByText("No leads yet")).toBeNull();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows an unknown rating, status and outcome as readable text and counts it", () => {
    api.result = { data: [lead({ rating: "lukewarm", status: "on_hold", outcome: "odd_outcome" })], isLoading: false, error: null };
    show();
    expect(screen.getByText("Lukewarm")).toBeInTheDocument();
    expect(screen.getByText("On hold")).toBeInTheDocument();
    expect(screen.getByText("Odd outcome")).toBeInTheDocument();
    expect(screen.getByText("1 other")).toBeInTheDocument();
  });
});
