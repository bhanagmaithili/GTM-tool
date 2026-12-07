import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RulesEditor } from "./RulesEditor";

const rules = {
  hot: { profile: 70, activity: 40 }, ready: { profile: 50, activity: 40, combined: 100 }, nurture_profile: 50, activity_cap: 100, activity_floor: -100, profile_max: 100,
  activity: { demo_request: 50, email_open: 5 }, decay: [[7, 100], [30, 75]], employees: [[1000, 25], [0, 0]], revenue_usd: [[100000000, 16], [0, 0]], industry_points: { core: 10, adjacent: 5 },
  industry_core: ["saas"], industry_adjacent: ["fintech"], title_tiers: { p0: { points: 40, words: ["vp implementation"] }, p1: { points: 25, words: [] }, p2: { points: 10, words: [] } }, not_a_fit_words: ["student"], personal_domains: ["gmail.com"],
};
const view = (over = {}) => ({ rules, defaults: rules, changed: [], saved_by: null, saved_at: null, can_edit: true, ...over });
const roles = { duties: { not_a_fit: "Confirm or overturn a Not a fit" }, people: { not_a_fit: [] }, users: [{ id: "u1", name: "Avinash" }] };
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RulesEditor /></QueryClientProvider>);

describe("Lead scoring rules", () => {
  afterEach(() => vi.restoreAllMocks());

  it("saves only the rules that were changed, and the save stays off until something changes", async () => {
    const sent: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).endsWith("/roles")) return new Response(JSON.stringify(roles), { status: 200, headers: { "Content-Type": "application/json" } });
      if (init?.method === "PUT") sent.push(JSON.parse(String(init.body)));
      return new Response(JSON.stringify(view(init?.method === "PUT" ? { changed: ["hot"], saved_by: "Raghav", saved_at: "2026-12-04T10:00:00" } : {})), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    show();
    const save = await screen.findByRole("button", { name: "Save rules" });
    expect((save as HTMLButtonElement).disabled).toBe(true);
    const hot = screen.getByLabelText("Hot: profile at least");
    await userEvent.clear(hot);
    await userEvent.type(hot, "80");
    await userEvent.click(screen.getByRole("button", { name: "Save rules" }));
    expect(sent).toEqual([{ rules: { hot: { profile: 80, activity: 40 } } }]);
  });

  it("a word list is edited one word a line, and a refused save leaves the edits in place to fix", async () => {
    const sent: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).endsWith("/roles")) return new Response(JSON.stringify(roles), { status: 200, headers: { "Content-Type": "application/json" } });
      if (init?.method === "PUT") {
        sent.push(JSON.parse(String(init.body)));
        return new Response(JSON.stringify({ detail: "Hot / profile: a whole number from 0 to 500." }), { status: 422, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify(view()), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    show();
    const words = await screen.findByLabelText("Job title words that mean Not a fit");
    await userEvent.type(words, "{enter}intern");
    await userEvent.click(screen.getByRole("button", { name: "Save rules" }));
    expect(sent).toEqual([{ rules: { not_a_fit_words: ["student", "intern"] } }]);
    expect((screen.getByRole("button", { name: "Save rules" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("a person who cannot change the rules reads them and sees no save button", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(view({ can_edit: false })), { status: 200, headers: { "Content-Type": "application/json" } }));
    show();
    expect(await screen.findByText(/Raghav changes them/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save rules" })).toBeNull();
  });
});
