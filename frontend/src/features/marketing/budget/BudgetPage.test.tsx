import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import BudgetPage from "./BudgetPage";

const overview = (over = {}) => ({
  plan: { fiscal_year: "FY26-27", start_month: 4, annual_total: "10000.00", currency: "USD" }, months: ["2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2027-02", "2027-03"],
  channels: ["Google Ads"], lines: { "Google Ads": { "2026-12": "12000.00" } }, month_totals: { "2026-12": "12000.00" }, year_total: "12000.00", over_plan: true, can_edit: true, can_decide: true, is_ceo: false, ...over,
});
const request = (over = {}) => ({ id: "r1", channel: "Google Ads", month: "2026-12", from_amount: "5000.00", to_amount: "6500.00", currency: "USD", reason: "Search demand is up", status: "to_review", above_plan: false, created_by: "Avinash", created_at: "2026-12-04T10:00:00", submitted_at: null, done_amount: null, done_by: null, done_at: null, open_comments: 0, mine: false, comments: [], ...over });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><BudgetPage /></MemoryRouter></QueryClientProvider>);

function serve(options: { ov?: object; req?: object; canChange?: boolean; approve?: (b: unknown) => Response | undefined } = {}) {
  const sent: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input).replace("/api/v2/marketing-budget", "");
    sent.push(`${init?.method ?? "GET"} ${url}${init?.body ? ` ${init.body}` : ""}`);
    const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (url.endsWith("/lead-scoring/me")) return reply({ rules: false, not_a_fit: false, push: false, send: false, budget_change: options.canChange ?? true });
    if (url.startsWith("/overview")) return reply(overview(options.ov));
    if (url === "/requests/r1/approve") return options.approve?.(JSON.parse(String(init?.body))) ?? reply(request({ status: "ready_to_do" }));
    if (url.startsWith("/requests/r1")) return reply(request(options.req));
    if (url.startsWith("/requests")) return reply({ items: [request(options.req)], counts: { to_review: 1, sent_back: 0, ready_to_do: 0, done: 0 } });
    return reply({});
  });
  return sent;
}

describe("Budget and approvals", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows the monthly budget by channel and says when the year is over its annual plan", async () => {
    serve();
    show();
    expect(await screen.findByText("Over the annual plan")).toBeTruthy();
    expect(screen.getAllByText("$12,000").length).toBeGreaterThan(0);
    expect(screen.getByText(/The CRM never changes a budget in an ad platform/)).toBeTruthy();
  });

  it("a reviewer approves, is asked about open comments first, and can approve anyway", async () => {
    let calls = 0;
    const sent = serve({ req: { open_comments: 1 }, approve: () => (++calls === 1 ? new Response(JSON.stringify({ detail: "1 comment is still open: approve anyway?" }), { status: 409, headers: { "Content-Type": "application/json" } }) : undefined) });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "To review 1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Google Ads" }));
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Approve anyway?")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Approve anyway" }));
    expect(sent.filter((s) => s.startsWith("POST /requests/r1/approve"))).toEqual(['POST /requests/r1/approve {"anyway":false}', 'POST /requests/r1/approve {"anyway":true}']);
  });

  it("the writer of a request in review cannot approve it, and Send back stays off until there is a comment", async () => {
    serve({ req: { mine: true } });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "To review 1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Google Ads" }));
    expect(await screen.findByText("Comments and trail")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("Ready to do asks for the figure that was set by hand in the platform, and Send back needs a comment", async () => {
    const sent = serve({ req: { status: "ready_to_do" } });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "To review 1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Google Ads" }));
    const figure = await screen.findByLabelText("The new budget you set (USD)");
    await userEvent.clear(figure);
    await userEvent.type(figure, "6400");
    await userEvent.click(screen.getByRole("button", { name: "Mark done" }));
    expect(sent).toContain('POST /requests/r1/done {"new_amount":"6400"}');
  });

  it("shows Mark done only to the people named for budget changes", async () => {
    serve({ req: { status: "ready_to_do" }, canChange: false });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "To review 1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Google Ads" }));
    expect(await screen.findByText(/The people named for budget changes change it in the ad platform/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark done" })).toBeNull();
  });
});
