import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { LeadsTab } from "./LeadsTab";

const api = vi.hoisted(() => ({
  result: {} as Record<string, unknown>,
  can: true,
  setEnd: vi.fn(),
  convert: vi.fn(),
  statuses: ["converted to deal", "not interested", "no response", "closed"],
}));
vi.mock("./api", () => ({
  useCapturedLeads: () => api.result,
  useEndStatuses: () => ({ data: { statuses: api.statuses } }),
  useSetEndStatus: () => ({ mutate: api.setEnd, isPending: false }),
  useConvertLead: () => ({ mutate: api.convert, isPending: false }),
}));
vi.mock("@/shared/session/me", () => ({ useCan: () => api.can, useMe: () => ({ data: null, isLoading: false }) }));
vi.mock("./FollowupCard", () => ({ FollowupCard: () => null }));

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

  it("shows only open leads by default and keeps the ended ones under the Ended filter, with counts", () => {
    api.result = { data: [lead({}), lead({ lead_id: "l2", name: "Di Ray", end_status: "not interested" })], isLoading: false, error: null };
    show();
    expect(screen.getByText("Cy Foe")).toBeInTheDocument();
    expect(screen.queryByText("Di Ray")).toBeNull();
    expect(screen.getByRole("radio", { name: "Open (1)" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "Ended (1)" }));
    expect(screen.getByText("Di Ray")).toBeInTheDocument();
    expect(screen.queryByText("Cy Foe")).toBeNull();
    expect((screen.getByLabelText("How Di Ray ended") as HTMLSelectElement).value).toBe("not interested");
    fireEvent.click(screen.getByRole("radio", { name: "All (2)" }));
    expect(screen.getByText("Cy Foe")).toBeInTheDocument();
    expect(screen.getByText("Di Ray")).toBeInTheDocument();
  });

  it("says so when every lead has ended and when none has", () => {
    api.result = { data: [lead({ end_status: "closed" })], isLoading: false, error: null };
    show();
    expect(screen.getByText(/No open leads: every lead has ended/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Ended (1)" }));
    expect(screen.getByText("Cy Foe")).toBeInTheDocument();
  });

  it("ends a lead from a dropdown that shows the chosen value, and reopens it", () => {
    api.setEnd.mockClear();
    api.result = { data: [lead({})], isLoading: false, error: null };
    show();
    const pick = screen.getByLabelText("How Cy Foe ended") as HTMLSelectElement;
    expect(pick.value).toBe("");
    expect(within(pick).getAllByRole("option").map((option) => option.textContent)).toEqual(["Open", "Not interested", "No response", "Closed"]);
    fireEvent.change(pick, { target: { value: "no response" } });
    expect(api.setEnd).toHaveBeenCalledWith({ leadId: "l1", endStatus: "no response" }, expect.anything());
    fireEvent.change(pick, { target: { value: "" } });
    expect(api.setEnd).toHaveBeenLastCalledWith({ leadId: "l1", endStatus: null }, expect.anything());
  });

  it("offers Convert to deal, and says in plain words when it cannot", () => {
    api.convert.mockClear();
    api.result = { data: [lead({}), lead({ lead_id: "l2", name: "Di Ray", convert_blocked: "This lead isn't matched to a company in the CRM yet, so there is no account to put a deal on." })], isLoading: false, error: null };
    show();
    const buttons = screen.getAllByRole("button", { name: "Convert to deal" });
    expect(buttons).toHaveLength(2);
    expect(buttons[0]).toBeEnabled();
    expect(buttons[1]).toBeDisabled();
    expect(screen.getByText(/isn't matched to a company in the CRM yet/)).toBeInTheDocument();
    fireEvent.click(buttons[0]);
    expect(api.convert).toHaveBeenCalledWith("l1", expect.anything());
  });

  it("shows a converted lead with its deal and no way to change or convert it again", () => {
    api.result = { data: [lead({ end_status: "converted to deal", deal_id: "d1" })], isLoading: false, error: null };
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Ended (1)" }));
    expect(screen.getByText("Converted to deal")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the deal" })).toHaveAttribute("href", "/deals/d1");
    expect(screen.queryByRole("button", { name: "Convert to deal" })).toBeNull();
    expect(screen.queryByLabelText("How Cy Foe ended")).toBeNull();
  });

  it("is read-only for people who do not work event leads", () => {
    api.can = false;
    api.result = { data: [lead({}), lead({ lead_id: "l2", name: "Di Ray", end_status: "closed" })], isLoading: false, error: null };
    show();
    expect(screen.queryByLabelText(/ended/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Convert to deal" })).toBeNull();
    expect(screen.getByText("Open", { selector: "span" })).toBeInTheDocument();
    api.can = true;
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

  it("stacks each lead as a card at narrow widths with every column's content, and keeps the table from md", () => {
    api.result = { data: [lead({})], isLoading: false, error: null };
    const { container } = show();
    const row = container.querySelector("tbody tr") as HTMLElement;
    expect(row.className).toContain("flex-col");
    expect(row.className).toContain("md:table-row");
    expect(container.querySelector("thead")?.className).toContain("hidden");
    expect(within(row).getByText("Send the demo link")).toBeInTheDocument();
    expect(within(row).getByText("Next step")).toBeInTheDocument();
    expect(within(row).getByText("Captured")).toBeInTheDocument();
    expect(within(row).getByText("Ada")).toBeInTheDocument();
    expect(within(row).getAllByText(/Dec/).length).toBe(2);
  });

  it("has no fixed widths or sideways scrolling classes", () => {
    api.result = { data: [lead({})], isLoading: false, error: null };
    const { container } = show();
    const classes = Array.from(container.querySelectorAll("[class]")).map((node) => node.getAttribute("class") ?? "").join(" ");
    expect(classes).not.toMatch(/overflow-x-|min-w-\[|(^|\s)w-\d|(^|\s)w-\[/);
  });

  it("shows dates and unknown values as words, never raw ISO or snake_case", () => {
    api.result = { data: [lead({ status: "weird_status", outcome: "odd_outcome", rating: "lukewarm" })], isLoading: false, error: null };
    const { container } = show();
    expect(container.textContent).not.toMatch(/2026-12|T15:00|_/);
    expect(screen.getByText("Weird status")).toBeInTheDocument();
    expect(screen.getByText("Odd outcome")).toBeInTheDocument();
    expect(screen.getByText("Lukewarm")).toBeInTheDocument();
    expect(screen.getByText(/Due .*Dec/)).toBeInTheDocument();
  });

  it("gives the rating as a badge with words, and shows the time when the capturer is missing", () => {
    api.result = { data: [lead({}), lead({ lead_id: "l2", name: "Di Ray", rating: "warm", captured_by: null })], isLoading: false, error: null };
    show();
    expect(screen.getByText("Hot")).toBeInTheDocument();
    expect(screen.getByText("Warm")).toBeInTheDocument();
    expect(screen.getAllByText(/Dec/).length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText("Unknown")).toBeNull();
  });

  it("lets long names and notes wrap", () => {
    api.result = { data: [lead({ name: "Alexandria Montgomery-Featherstonehaugh", next_step: "Call back ".repeat(30) })], isLoading: false, error: null };
    const { container } = show();
    expect(container.querySelectorAll("td.break-words").length).toBeGreaterThanOrEqual(5);
  });
});
