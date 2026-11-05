import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SectionOverview } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import SourcingPage from "./SourcingPage";

const state = vi.hoisted(() => ({ can: true, overview: null as SectionOverview | null, enabled: [] as (boolean | undefined)[], exportCsv: vi.fn(async () => "Company\n"), apiBlob: vi.fn(async () => new Blob(["x"])), download: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ isLoading: false }), useCan: () => state.can }));
vi.mock("@/shared/api/generated/migration/migration", () => ({ useListOlderAccounts: () => ({ data: { items: [{ company_id: "a1" }, { company_id: "a2" }] } }) }));
vi.mock("./OlderAccounts", () => ({ OlderAccounts: () => <div>Older list</div> }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ useListRepNotAFit: () => ({ data: [] }) }));
vi.mock("./RepNotAFit", () => ({ RepNotAFit: () => <div>Rep not a fit list</div> }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ useListPausesToReview: () => ({ data: [] }) }));
vi.mock("./PausesToReview", () => ({ PausesToReview: () => <div>Pauses list</div> }));
vi.mock("./ResearchQueue", () => ({ ResearchQueue: ({ motion }: { motion: string }) => <div>Queue for {motion}</div> }));
vi.mock("./RunLog", () => ({ RunLog: () => null }));
vi.mock("./SignalsTab", () => ({ SignalsTab: () => <div>Signals list</div> }));
vi.mock("./BacklogTab", () => ({ BacklogTab: ({ section }: { section: string }) => <div>Backlog for {section}</div> }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useGetSourcingOverview: (_params: unknown, options: { query: { enabled: boolean } }) => {
    state.enabled.push(options.query.enabled);
    return { data: state.overview, isLoading: false, error: null };
  },
  getGetSourcingOverviewQueryKey: () => ["overview"],
  getListSourcingRunsQueryKey: () => ["runs"],
  startSourcingRun: vi.fn(),
  useListIgnoredSourcedAccounts: () => ({ data: undefined }),
  exportSourcingQueue: state.exportCsv,
  getExportSourcingQueueXlsxUrl: (params: { category?: string[] }) => `/xlsx?category=${(params.category ?? []).join("|")}`,
}));
vi.mock("@/shared/api/http", async (load) => ({ ...(await load<object>()), apiBlob: state.apiBlob }));
vi.mock("@/shared/lib/csv", async (load) => ({ ...(await load<object>()), downloadBlob: state.download }));

const motion = (fields: Partial<SectionOverview["motions"][number]>) =>
  ({ motion: "M1", label: "M1 Enterprise", pending_review: 0, resubmitted: 0, agency_review: 0, possible_duplicates: 0, test_rows: 0, active_run: null, last_run: null, run_time: "09:00", timezone: "UTC", schedule_on: false, target_qualified: 20, max_researched: 60, max_rounds: 6, ...fields }) as SectionOverview["motions"][number];

const view = (fields: Partial<SectionOverview> = {}): SectionOverview => ({
  section: "sales", label: "Sales Account Sourcing", connected: true, can_run: true, can_set_up: false, test_defaults: { target_qualified: 5, max_researched: 15, max_rounds: 4 }, ignore_defaults: { not_a_fit: "2027-04-30", review_later: "2027-01-30" },
  motions: [motion({ pending_review: 1, agency_review: 2 }), motion({ motion: "M2", label: "M2 Mid-market & SMB" })], ...fields,
});

function show(path = "/sales-sourcing") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <TooltipProvider>
        <SourcingPage section="sales" />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("Sourcing page", () => {
  beforeEach(() => {
    state.can = true;
    state.overview = view();
    state.enabled = [];
  });

  it("stays closed, and asks the server for nothing, without the section's permission", () => {
    state.can = false;
    show();
    expect(screen.getByText("This section isn't part of your role")).toBeTruthy();
    expect(screen.queryByText("Find new accounts")).toBeNull();
    expect(state.enabled).toEqual([false]);
  });

  it("shows a queue per motion with what's waiting, opening the first by default", () => {
    show();
    expect(screen.getByRole("tab", { name: /M1 Enterprise/ }).textContent).toContain("3");
    expect(screen.getByRole("tab", { name: /M2 Mid-market/ })).toBeTruthy();
    expect(screen.getByText("Queue for M1")).toBeTruthy();
  });

  it("opens the motion the link names", () => {
    show("/sales-sourcing?motion=M2");
    expect(screen.getByText("Queue for M2")).toBeTruthy();
  });

  it("opens Account Backlog from the link, in place of the queues and research buttons", () => {
    show("/sales-sourcing?tab=backlog");
    expect(screen.getByText("Backlog for sales")).toBeTruthy();
    expect(screen.queryByText("Queue for M1")).toBeNull();
    expect(screen.queryByRole("button", { name: /Find new accounts/ })).toBeNull();
    expect(screen.getByRole("radio", { name: "Account Backlog" }).getAttribute("aria-checked")).toBe("true");
  });

  it("opens Signals from the link on sales, and only there", () => {
    show("/sales-sourcing?tab=signals");
    expect(screen.getByText("Signals list")).toBeTruthy();
    expect(screen.queryByText("Queue for M1")).toBeNull();
    expect(screen.getByRole("radio", { name: "Signals" })).toBeTruthy();
  });

  it("says when Studio isn't connected", () => {
    state.overview = view({ connected: false });
    show();
    expect(screen.getByRole("status").textContent).toContain("isn't connected");
  });

  it("won't start a second real run while one is going, but a test run doesn't block it", () => {
    const run = { status: "running", is_test: false, target_qualified: 20, counts: {}, queued_at: new Date().toISOString() };
    state.overview = view({ motions: [motion({ active_run: run as never })] });
    show();
    expect((screen.getByRole("button", { name: /Research running/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("keeps Find new accounts open while only a test run is going", () => {
    const run = { status: "running", is_test: true, target_qualified: 5, counts: {}, queued_at: new Date().toISOString() };
    state.overview = view({ motions: [motion({ active_run: run as never })] });
    show();
    expect((screen.getByRole("button", { name: /Find new accounts/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("exports the filtered queue as Excel or CSV", async () => {
    show("/sales-sourcing?category=HR&category=Fintech");
    const open = () => fireEvent.keyDown(screen.getByRole("button", { name: "Export" }), { key: "Enter" });
    open();
    fireEvent.click(await screen.findByRole("menuitem", { name: /Excel/ }));
    await waitFor(() => expect(state.apiBlob).toHaveBeenCalledWith("/xlsx?category=HR|Fintech"));
    await waitFor(() => expect(state.download.mock.calls[0][0]).toMatch(/^sourcing-M1.*\.xlsx$/));
    state.download.mockClear();
    open();
    fireEvent.click(await screen.findByRole("menuitem", { name: "CSV" }));
    await waitFor(() => expect(state.exportCsv).toHaveBeenCalledWith(expect.objectContaining({ section: "sales", motion: "M1", category: ["HR", "Fintech"] })));
    await waitFor(() => expect(state.download.mock.calls[0][0]).toMatch(/^sourcing-M1.*\.csv$/));
  });
});
