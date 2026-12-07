import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import LeadScoringPage from "./LeadScoringPage";

vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: undefined }) }));

const allowed = { rules: true, not_a_fit: true, push: true, send: true };
const person = (more = {}) => ({ lead_id: "l1", name: "Jo Lee", company: "Acme", title: "VP Professional Services", source: "Demo request", band: "hot", band_label: "Hot", profile: 100, activity: 50, combined: 150, pushed: false, disqualified_for: null, ...more });
const people = { items: [person(), person({ lead_id: "l2", name: "Al Kim", band: "p2_low_priority", band_label: "P2 low priority", profile: null, activity: 0, combined: null })], counts: { hot: 1, ready_for_sdr: 0, p1_nurture: 0, p2_low_priority: 1, disqualified: 0 } };
const notAFit = [{ lead_id: "n1", name: "Priya Rao", company: "Icertis", title: "Director, Contract Operations", source: "Event: Technavik 2.0", marked_by: "AI", reason: "Company outside target market", profile: 45, activity: 12 }];
const why = { person: person(), profile: [{ label: "Company size 2,000 employees", points: 25 }, { label: "P0 job title (VP Professional Services)", points: 45 }], activity: [{ label: "Demo request (today, 100% kept)", points: 50 }, { label: "Personal email address", points: -10 }], history: [{ at: "2026-12-02T09:00:00", why: "Scored: profile 100, activity 40", band: "hot" }], push_reason: null };

function route(extra: Record<string, unknown> = {}) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = url.endsWith("/me") ? allowed : url.includes("/not-a-fit") && !init?.method ? notAFit : url.includes("/why") ? why : url.includes("/push") ? { ...person(), pushed: true } : url.includes("/recompute") ? { scored: 2 } : people;
    if (init?.method === "POST" && url.includes("/push")) (extra.pushed as (b: unknown) => void | undefined)?.(JSON.parse(String(init.body)));
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
}
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><LeadScoringPage /></MemoryRouter></QueryClientProvider>);

describe("Not a fit, to review", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists who marked it and why, Confirm is one click, and Overturn asks for a reason first", async () => {
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      calls.push(`${init?.method ?? "GET"} ${url.replace("/api/v2/lead-scoring", "")}${init?.body ? ` ${init.body}` : ""}`);
      const body = url.endsWith("/me") ? allowed : init?.method === "POST" ? { result: "ok" } : url.includes("/not-a-fit") ? notAFit : people;
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    show();
    await userEvent.click(await screen.findByRole("button", { name: /Not a fit, to review/ }));
    const row = (await screen.findByText("Company outside target market")).closest("tr") as HTMLElement;
    expect(within(row).getByText("AI")).toBeTruthy();
    await userEvent.click(within(row).getByRole("button", { name: "Overturn" }));
    const buttons = within(row).getAllByRole("button", { name: "Overturn" });
    const go = buttons[buttons.length - 1] as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    await userEvent.type(within(row).getByLabelText("Why overturn?"), "Real buyer");
    await userEvent.click(go);
    expect(calls).toContain('POST /leads/n1/overturn-not-a-fit {"reason":"Real buyer"}');
  });
});

describe("LeadScoringPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists the scored people with their band and scores, and says 'Not enough data' when there is none", async () => {
    route();
    show();
    const row = (await screen.findByRole("button", { name: "Jo Lee" })).closest("tr") as HTMLElement;
    expect(within(row).getByText("Hot")).toBeTruthy();
    expect(within(row).getByText("150")).toBeTruthy();
    expect(within(screen.getByRole("button", { name: "Al Kim" }).closest("tr") as HTMLElement).getByText("Not enough data")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Hot 1" })).toBeTruthy();
  });

  it("opens Why this score with each contribution and its points, and a push needs a reason", async () => {
    const sent = vi.fn();
    route({ pushed: sent });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Jo Lee" }));
    expect(await screen.findByText("P0 job title (VP Professional Services)")).toBeTruthy();
    expect(screen.getByText("+50")).toBeTruthy();
    expect(screen.getByText("-10")).toBeTruthy();
    const push = screen.getByRole("button", { name: "Push to sales" }) as HTMLButtonElement;
    expect(push.disabled).toBe(false);  // a reason from the list needs no line
    await userEvent.selectOptions(screen.getByLabelText(/the reason/), "other");
    expect(push.disabled).toBe(true);  // Other needs the line
    await userEvent.type(screen.getByLabelText("Say why"), "Asked for a demo at the dinner");
    await userEvent.click(push);
    expect(sent).toHaveBeenCalledWith({ kind: "other", reason: "Asked for a demo at the dinner" });
  });
});
