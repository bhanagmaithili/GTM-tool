import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentsPanel } from "./DocumentsPanel";
import EventDetailPage from "./EventDetailPage";
import { FitSummary } from "./FitSummary";
import { ProgressPanel } from "./ProgressPanel";
import { Stepper } from "./Stepper";

const api = vi.hoisted(() => ({ detail: null as unknown, can: [] as string[], spend: { can_edit: true, lines: [], totals: [], categories: [], approvals: [], history: [] } as unknown }));
vi.mock("@/shared/api/generated/events/events", async (load) => ({ ...(await load<object>()), useEventDetail: () => ({ data: api.detail, isLoading: false, error: null }), useListEventSpendLines: () => ({ data: api.spend }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({ useCan: (capability: string) => api.can.includes(capability), useMe: () => ({ data: null, isLoading: false }) }));
vi.mock("./EventTasks", () => ({ EventTasks: (props: { eventId: string; canEdit: boolean }) => <div data-testid="event-tasks">{props.eventId} {String(props.canEdit)}</div> }));

const LONG = "Example_Summit_2026_Sponsorship_Agreement_Final_Signed_Version_With_Exhibitor_Terms_And_Conditions_v12.pdf";
const detail = (fields: object = {}) => ({
  can_edit: true,
  stages: ["Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done"],
  next_status: "Confirmed",
  confirm_blockers: ["an agreement", "a quote"],
  event: { id: "e1", name: "A very long event name that goes on and on for the Example Summit of London 2026", status: "Quoted", type: "tradeshow", currency: "USD", expected_cost_cents: 100000 },
  fit_summary: { accounts: 12, people: 40, top_titles: ["VP Services", "CIO"], by_tier: { a: 3, b_list: 9 } },
  progress: { overall: { done: 3, total: 16, percent: 19 }, by_stage: { Proposed: { done: 3, total: 4, percent: 75 } }, by_area: { brand_new_area: { done: 1, total: 2, percent: 50 }, events: { done: 2, total: 5, percent: 40 } } },
  approvals: [{ id: "a1", kind: "qualification", status: "approved", description: "x", amount_cents: null, currency: null, history: [] }],
  documents: [{ id: "d1", kind: "agreement", filename: LONG, url: "https://drive.example/x" }],
  checklist: [{ id: "c1", label: "Book flights", stage: "Quoted", status: "done", required: true, history: [] }],
  tabs: [{ key: "accounts", label: "Accounts", ready: true }, { key: "results", label: "Results", ready: false }],
  ...fields,
});

function page(path = "/events/e1") {
  const client = new QueryClient();
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes><Route path="/events/:id" element={<EventDetailPage />} /></Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { api.detail = detail(); api.can = []; window.localStorage.clear(); });

describe("Event overview layout", () => {
  it("is one full-width column with min-w-0 and no fixed or two-column grid classes", () => {
    const { container } = page();
    const html = container.innerHTML;
    expect(html).not.toMatch(/lg:grid-cols-2|sm:grid-cols-2|grid-cols-2/);
    expect(html).not.toMatch(/\sw-\[?\d{3,}|min-w-\[?\d{3,}|min-w-(8|9|\d{2})\d?\b/);
    expect(container.querySelector("#overview-approvals")?.parentElement).toHaveClass("min-w-0", "flex-col");
    expect(container.querySelector("[role=tablist]")?.parentElement).toHaveClass("min-w-0", "px-4");
  });

  it("wraps a long event title instead of cutting it", () => {
    page();
    expect(screen.getByRole("heading", { level: 1 }).firstElementChild).toHaveClass("whitespace-normal", "break-words");
  });

  it("wraps a long document filename", () => {
    const { container } = render(<DocumentsPanel eventId="e1" canEdit documents={[{ id: "d1", kind: "agreement", filename: LONG, url: "https://drive.example/x" } as never]} onChange={vi.fn()} />);
    const link = screen.getByRole("link", { name: LONG });
    // The link may sit in a span inside the row's text container: walk up until one ancestor carries both wrapping classes.
    let wrapper: HTMLElement | null = link.parentElement;
    while (wrapper && !(wrapper.classList.contains("min-w-0") && wrapper.classList.contains("break-words"))) wrapper = wrapper.parentElement;
    expect(wrapper).not.toBeNull();
    expect(wrapper).toHaveClass("min-w-0", "break-words");
    expect(wrapper?.closest("[data-testid=document-row]")).not.toBeNull();
    expect(container.querySelector("button")).toHaveClass("shrink-0");
  });

  it("lists every section in a jump bar, with counts in the headers", () => {
    page();
    const jump = screen.getByRole("navigation", { name: "Overview sections" });
    expect(within(jump).getAllByRole("button").map((b) => b.textContent)).toEqual(["Fit summary", "Progress", "Approvals", "Documents", "Checklist", "Spend", "Tasks"]);
    expect(screen.getByRole("button", { name: /Approvals/, expanded: true })).toHaveTextContent("1 request");
    expect(screen.getByRole("button", { name: /Approvals/, expanded: true })).toHaveTextContent("1 of 1 decided");
    expect(screen.getByRole("button", { name: /Documents/, expanded: true })).toHaveTextContent("1 document");
    expect(screen.getByRole("button", { name: /Checklist/, expanded: true })).toHaveTextContent("1 of 1 done");
    expect(screen.getByRole("button", { name: /Progress/, expanded: true })).toHaveTextContent("3 of 16 done");
  });

  it("folds a section away keeping its heading and count, and remembers it", () => {
    const { container } = page();
    const header = screen.getByRole("button", { name: /Documents/, expanded: true });
    fireEvent.click(header);
    const folded = screen.getByRole("button", { name: /Documents/, expanded: false });
    expect(folded).toHaveTextContent("1 document");
    expect(container.querySelector("#overview-documents-body")).toHaveAttribute("hidden");
    expect(window.localStorage.getItem("events.overview.collapsed")).toBe('["documents"]');
    fireEvent.click(screen.getByRole("navigation", { name: "Overview sections" }).querySelectorAll("button")[3]);
    expect(screen.getByRole("button", { name: /Documents/, expanded: true })).toBeInTheDocument();
  });

  it("keeps every panel reachable: ask, attach, checklist and edit actions", () => {
    page();
    expect(screen.getByRole("button", { name: "Edit details" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Move to Confirmed" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Attach document" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add item" })).toBeInTheDocument();
    expect(screen.getByText("Confirmed needs an agreement and a quote.")).toHaveAttribute("role", "status");
  });
});

describe("Fit summary", () => {
  it("shows readable text, never raw JSON", () => {
    const { container } = render(<FitSummary summary={{ accounts: 12, people: 40, top_titles: ["VP Services", "CIO"], by_tier: { a: 3 }, ok: true }} />);
    expect(container.textContent).not.toMatch(/[{}"]/);
    expect(screen.getByText("Accounts:")).toBeInTheDocument();
    expect(container.textContent).toContain("Top titles: VP Services, CIO");
    expect(container.textContent).toContain("Ok: Yes");
  });

  it("says what is coming when there is nothing yet", () => {
    render(<FitSummary summary={null} />);
    expect(screen.getByText(/will show here once it is built/)).toBeInTheDocument();
  });
});

describe("Progress and Stepper", () => {
  it("humanises an unknown area and puts the bars in one column", () => {
    const { container } = render(<ProgressPanel progress={detail().progress as never} />);
    expect(screen.getByText("Brand new area")).toBeInTheDocument();
    expect(container.innerHTML).not.toContain("grid-cols-2");
  });

  it("shows an unknown current status as its own highlighted chip", () => {
    render(<Stepper stages={["Proposed", "Qualified"]} current="on_hold" />);
    expect(screen.getByText(/On hold/).closest("li")).toHaveAttribute("aria-current", "step");
  });
});

describe("Tabs and header", () => {
  it("wraps the tab bar and keeps the Soon badge on one line", () => {
    const { container } = page();
    expect(container.querySelector("[role=tablist]")).toHaveClass("flex-wrap");
    expect(screen.getByRole("tab", { name: /Results/ })).toHaveClass("whitespace-nowrap");
  });

  it("keeps the chosen tab in the address", () => {
    page("/events/e1?tab=accounts");
    expect(screen.getByRole("tab", { name: /Accounts/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "Overview" }));
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
  });

  it("hides Booth capture without the capability and shows it, as a link, with it", () => {
    const first = page();
    expect(screen.queryByText("Booth capture")).toBeNull();
    first.unmount();
    api.can = ["work_event_leads"];
    page();
    const link = screen.getByRole("link", { name: "Booth capture" });
    expect(link).toHaveAttribute("href", "/events/during");
    expect(link.querySelector("button")).toBeNull();
  });

  it("shows no edit actions to a read-only person", () => {
    api.detail = detail({ can_edit: false });
    page();
    expect(screen.queryByRole("button", { name: "Edit details" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Move to/ })).toBeNull();
  });

  it("has a Tasks section for the event, with a jump link, that follows who can edit", () => {
    page();
    expect(within(screen.getByRole("navigation", { name: "Overview sections" })).getByRole("button", { name: "Tasks" })).toBeInTheDocument();
    expect(screen.getByTestId("event-tasks")).toHaveTextContent("e1 true");
    api.detail = detail({ can_edit: false });
    cleanup();
    page();
    expect(screen.getByTestId("event-tasks")).toHaveTextContent("e1 false");
  });
});

describe("Stage labels by type (E4)", () => {
  it("shows the type's word for a stage and keeps the stage as the current one", () => {
    render(<Stepper stages={["Proposed", "Qualified", "Quoted"]} current="Quoted" labels={{ Quoted: "Costed" }} />);
    expect(screen.getByText("Costed").closest("li")?.getAttribute("aria-current")).toBe("step");
    expect(screen.queryByText("Quoted")).toBeNull();
    expect(screen.getByText("Proposed")).toBeTruthy();
  });
});
