import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import OverviewPage from "./OverviewPage";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });

const row = (more = {}) => ({ channel: "LinkedIn Ads", leads: 10, mqls: 4, sqls: 1, opportunities: 1, closed_won: 0, pipeline_usd: "40000.00", won_usd: "0", spend: "800.00", budget: "1000.00", cost_per_lead: "80.00", cost_per_mql: "200.00", cost_per_sql: "800.00", ...more });
const overview = (more = {}) => ({
  period: { start: "2026-11-05", end: "2026-12-04", days: 30 }, funnel: { leads: 14, mqls: 6, sqls: 1, opportunities: 1, closed_won: 0, mql_accounts: 5, pipeline_usd: "40000.00" },
  targets: { fiscal_year: "FY26-27", mqls: 1485, pipeline_usd: 15900000, closed_won: 32 }, fiscal_year: { mqls: 154, pipeline_usd: "2000000.00", closed_won: 3, since: "2026-04-01" },
  split: { mqls: [{ channel: "LinkedIn Ads", group: "Paid", count: 4, pct: 66.7, members: [] }, { channel: "Other", group: "Other", count: 2, pct: 33.3, members: [{ channel: "Quora", count: 1 }, { channel: "Medium", count: 1 }] }], sqls: [], leads: [{ channel: "LinkedIn Ads", group: "Paid", count: 10, pct: 100, members: [] }] },
  bands: [{ key: "hot", label: "Hot MQL", count: 2 }, { key: "ready_for_sdr", label: "MQL", count: 4 }, { key: "p1_nurture", label: "Nurture", count: 3 }, { key: "p2_low_priority", label: "Low priority", count: 4 }, { key: "disqualified", label: "Not a fit", count: 1 }, { key: "pushed", label: "Pushed by marketing", count: 1 }],
  groups: [{ group: "Paid", rows: [row(), row({ channel: "Google Ads", spend: null, budget: null, cost_per_mql: null })], subtotal: { leads: 20, mqls: 8, sqls: 2, opportunities: 1, closed_won: 0, pipeline_usd: "40000.00", won_usd: "0", spend: "800.00", cost_per_mql: "200.00" } }],
  spend: { total: "800.00", cost_per_mql: "200.00", left_out_currencies: ["EUR"], source: "Uploaded ad exports (LinkedIn and Reddit)", as_of: "2026-12-03T10:00:00" },
  handoff: [{ lead_id: "l1", name: "Jo Lee", company: "Acme", channel: "LinkedIn Ads", band: "hot", pushed: true, combined: 150, since: "2026-12-03T10:00:00", assigned: false }],
  alerts: [{ key: "not_a_fit", title: "Not a fit, to review", count: 3, to: "/marketing/workflows/lead-scoring" }], ...more,
});
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><OverviewPage /></MemoryRouter></QueryClientProvider>);
function serve(body = overview()) {
  const urls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => { urls.push(String(input)); return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }); });
  return urls;
}

describe("Demand gen overview", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows MQLs and cost per MQL against the plan, the funnel, the bands and what to do first", async () => {
    serve();
    show();
    expect(await screen.findByText("154 of 1,485 this year (FY26-27)")).toBeTruthy();
    expect(screen.getAllByText("Cost per MQL")[0].parentElement?.textContent).toContain("$200.00");
    expect(screen.getByText("5 accounts")).toBeTruthy();
    const funnel = screen.getByLabelText("Funnel");
    expect(within(funnel).getByText("Leads").nextSibling?.textContent).toBe("14");
    expect(screen.getByLabelText("Bands").textContent).toContain("Pushed by marketing 1");
    expect(screen.getByRole("link", { name: /Not a fit, to review/ }).getAttribute("href")).toBe("/marketing/workflows/lead-scoring");
  });

  it("lists the channel split with counts and percentages, names what is inside Other, and switches between MQLs, SQLs and Leads", async () => {
    serve();
    show();
    const channels = await screen.findByLabelText("Channels");
    expect(within(channels).getByText("4 · 66.7%")).toBeTruthy();
    expect(within(channels).getByText(/Quora 1, Medium 1/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "SQLs" }));
    expect(await screen.findByText("Nothing in this period")).toBeTruthy();
  });

  it("leaves spend and cost blank where a channel has none, and says what was left out of the money", async () => {
    serve();
    show();
    const table = await screen.findByLabelText("By channel");
    const google = within(table).getByText("Google Ads").closest("tr") as HTMLElement;
    expect(within(google).getAllByRole("cell").map((c) => c.textContent).slice(-3)).toEqual(["", "", ""]);
    expect(within(table).getByText(/Left out, not in US dollars: EUR/)).toBeTruthy();
  });

  it("asks for the period and the hand-off band the person picks", async () => {
    const urls = serve();
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Last 90 days" }));
    await userEvent.click(await screen.findByRole("button", { name: "Hot MQL" }));
    expect(urls).toContain("/api/v2/demand-overview?days=90&band=hot");
  });
});
