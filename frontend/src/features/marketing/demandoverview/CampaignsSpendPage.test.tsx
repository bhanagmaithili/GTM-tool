import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import CampaignsSpendPage from "./CampaignsSpendPage";

const platform = (more = {}) => ({ impressions: 10000, clicks: 100, spend: "100.00", ctr: "1.00", cpc: "1.00", conversions: "3.0", conversion_rate: "3.00", cost_per_conversion: "33.33", ...more });
const crm = (more = {}) => ({ leads: 2, lead_rate: "2.00", cost_per_lead: "50.00", mqls: 1, cost_per_mql: "100.00", sqls: 0, opportunities: 0, closed_won: 0, pipeline_usd: "0", won_usd: "0", ...more });
const body = (more = {}) => ({
  period: { start: "2026-11-05", end: "2026-12-04", days: 30 }, left_out_currencies: ["EUR"], as_of: "2026-12-03T10:00:00", totals: { platform: platform(), matched_leads: 2, unmatched_leads: 1 },
  campaigns: [
    { channel: "LinkedIn Ads", campaign: "Q4 Lead Gen", campaign_id: "1001", platform: platform(), crm: crm(), matched: true, ad_groups: [{ name: "Retargeting", platform: platform(), ads: [{ name: "Video A", platform: platform({ spend: "60.00" }) }] }] },
    { channel: "Reddit Ads", campaign: "Dev subs", campaign_id: null, platform: platform({ spend: "50.00" }), crm: crm({ leads: 0, mqls: 0, lead_rate: "0.00", cost_per_lead: null, cost_per_mql: null }), matched: false, ad_groups: [] },
  ],
  unmatched: [{ channel: "Google Ads", utm_campaign: "brand-search", has_export: false, leads: 1, mqls: 1, sqls: 0, opportunities: 0, closed_won: 0, pipeline_usd: "0" }], ...more,
});
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><CampaignsSpendPage /></MemoryRouter></QueryClientProvider>);
function serve(data = body()) {
  const urls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => { urls.push(String(input)); return new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } }); });
  return urls;
}

describe("Campaigns and spend", () => {
  afterEach(() => vi.restoreAllMocks());

  it("labels the platform's numbers and the CRM's numbers as two groups and flags a campaign no lead matched", async () => {
    serve();
    show();
    const table = await screen.findByLabelText("Campaigns");
    expect(within(table).getByText("From the ad platform")).toBeTruthy();
    expect(within(table).getByText("From the CRM")).toBeTruthy();
    const q4 = within(table).getByText("Q4 Lead Gen").closest("tr") as HTMLElement;
    expect(within(q4).getAllByRole("cell").map((c) => c.textContent)).toContain("$33.33");
    const dev = within(table).getByText("Dev subs").closest("tr") as HTMLElement;
    expect(within(dev).getByText("No leads matched")).toBeTruthy();
  });

  it("opens a campaign to its ad groups and ads, with platform numbers only at that level", async () => {
    serve();
    show();
    expect(screen.queryByText("Retargeting")).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: "Show ad groups of Q4 Lead Gen" }));
    expect(await screen.findByText("Retargeting")).toBeTruthy();
    expect(screen.getByText("Video A")).toBeTruthy();
    expect(screen.getAllByText(/CRM numbers are for the whole campaign/).length).toBe(2);
  });

  it("lists people matched to no campaign, says what was left out, and filters by channel and period", async () => {
    const urls = serve();
    show();
    const apart = await screen.findByLabelText("Not matched to a campaign");
    expect(within(apart).getByText("brand-search")).toBeTruthy();
    expect(screen.getByText(/left out, not in US dollars: EUR/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Reddit Ads" }));
    expect(screen.queryByText("Q4 Lead Gen")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Last 7 days" }));
    expect(urls).toContain("/api/v2/demand-overview/campaigns?days=7");
  });

  it("says how to get data when there is no campaign spend in the period", async () => {
    serve(body({ campaigns: [], unmatched: [] }));
    show();
    expect(await screen.findByText("No campaign spend in this period")).toBeTruthy();
  });
});
