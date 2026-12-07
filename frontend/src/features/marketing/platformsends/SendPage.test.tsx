import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import SendPage from "./SendPage";

const counts = (more = {}) => ({ pending: 1, held: 0, sent: 0, failed: 0, skipped: 0, ...more });
const platforms = (connected = false, can_send = true) => ({ platforms: ["google_ads", "linkedin", "reddit", "meta", "openai"].map((key, i) => ({ key, label: ["Google Ads", "LinkedIn Ads", "Reddit Ads", "Meta Ads", "OpenAI Ads"][i], connected, counts: key === "google_ads" ? counts() : counts({ pending: 0 }) })), can_send });
const row = (more = {}) => ({ id: "e1", platform: "google_ads", person: "Jo Lee", company: "Acme", stage: "mql", stage_label: "MQL", event_time: "2026-12-02T09:00:00", value: "100.00", currency: "USD", identifier_kind: "click_id", identifier: "Cj0KCQ…7890", status: "pending", reason: null, attempts: 0, sent_at: null, ...more });
const mapping = (can_edit = true) => ({
  values: { mql: "100.00", sql: "5000.00" }, deal_stage: { demo_done: "sql", poc_agreed: "opportunity", closed_won: "closed_won" }, windows: { google_ads: 90, linkedin: 90, meta: 7, reddit: 30, openai: 30 },
  stages: [{ id: "demo_done", label: "Demo Done" }, { id: "poc_agreed", label: "Poc Agreed" }, { id: "closed_won", label: "Closed Won" }], events: { mql: "MQL", sql: "SQL", opportunity: "Opportunity", closed_won: "Closed won" },
  platforms: { google_ads: "Google Ads", linkedin: "LinkedIn Ads", reddit: "Reddit Ads", meta: "Meta Ads", openai: "OpenAI Ads" }, defaults: {}, changed: false, saved_by: null, saved_at: null, can_edit,
});
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><SendPage /></MemoryRouter></QueryClientProvider>);

function serve(options: { connected?: boolean; can?: boolean; rows?: object[] } = {}) {
  const sent: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input).replace("/api/v2/platform-sends", "");
    sent.push(`${init?.method ?? "GET"} ${url}${init?.body ? ` ${init.body}` : ""}`);
    const reply = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    if (url.startsWith("/mapping")) return reply(mapping(options.can ?? true));
    if (url.startsWith("/summary")) return reply(platforms(options.connected, options.can ?? true));
    if (url.startsWith("/rows?")) return reply({ items: options.rows ?? [row()] });
    if (url.includes("/send")) return reply({ platform: "google_ads", sent: options.connected ? 1 : 0, failed: options.connected ? 0 : 1, skipped: 0, connected: !!options.connected });
    return reply(row({ status: "held" }));
  });
  return sent;
}

describe("Send to platforms", () => {
  afterEach(() => vi.restoreAllMocks());

  it("says a platform is not connected, and Send asks first and then sends only after the click", async () => {
    const sent = serve();
    show();
    expect(await screen.findByText(/is not connected yet/)).toBeTruthy();
    expect(await screen.findByText("Jo Lee")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Send 1 to Google Ads" }));
    expect(sent.some((s) => s.includes("/send"))).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(sent).toContain("POST /platforms/google_ads/send");
  });

  it("unticking a row holds it back", async () => {
    const sent = serve({ connected: true });
    show();
    await userEvent.click(await screen.findByLabelText("Send Jo Lee: MQL"));
    expect(sent).toContain('PUT /rows/e1/hold {"held":true}');
  });

  it("a person who is not named for sending reads the list and cannot send or hold", async () => {
    serve({ can: false });
    show();
    expect((await screen.findByRole("button", { name: "Send 1 to Google Ads" }) as HTMLButtonElement).disabled).toBe(true);
    expect((await screen.findByLabelText("Send Jo Lee: MQL") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Build now" })).toBeNull();
  });

  it("Event mapping shows what each event is worth and saves a change for an admin; for anyone else it is read only", async () => {
    const sent = serve();
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Event mapping" }));
    const mql = await screen.findByLabelText(/MQL event/);
    await userEvent.clear(mql);
    await userEvent.type(mql, "150");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    const put = sent.find((line) => line.startsWith("PUT /mapping")) ?? "";
    expect(put).toContain('"mql":"150"');
    expect(put).toContain('"demo_done":"sql"');
    vi.restoreAllMocks();
    serve({ can: false });
    show();
    const tabs = await screen.findAllByRole("button", { name: "Event mapping" });
    await userEvent.click(tabs[tabs.length - 1] as HTMLElement);
    const fields = await screen.findAllByLabelText(/MQL event/);
    expect(fields[fields.length - 1]).toHaveProperty("disabled", true);
    expect(screen.getAllByText("Only a marketing admin changes the mapping.").length).toBeGreaterThan(0);
  });
});
