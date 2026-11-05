import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { EngageRow } from "@/shared/api/generated/model";
import { EngageOnLinkedIn } from "./EngageOnLinkedIn";

const api = vi.hoisted(() => ({ data: null as unknown, done: vi.fn(async () => undefined), asked: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-watch/linkedin-watch", () => ({
  useGetMyEngageItems: (...args: unknown[]) => {
    api.asked(...args);
    return { data: api.data };
  },
  markEngageItemDone: api.done,
  getGetMyEngageItemsQueryKey: () => ["engage"],
}));

const row = (change: Partial<EngageRow>): EngageRow => ({
  id: "i1", kind: "post", route: "account_owner", high_intent: true, deal_risk: false, priority: 2, account: { id: "a1", name: "Teciem" }, person_name: "Jo Lee",
  person_url: "https://www.linkedin.com/in/jo-lee/", post_url: "https://www.linkedin.com/feed/update/urn:li:activity:1/", post_author: "Teciem", post_text: "Welcome our new CCO",
  why: "A new Chief Customer Officer at an open deal.", engage_angle: "Congratulate, then ask about onboarding plans.", engaged_by: [], created_at: "2026-11-03T10:00:00Z", ...change,
});

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <EngageOnLinkedIn />
    </QueryClientProvider>,
  );
}

describe("Engage on LinkedIn", () => {
  it("shows deal risk with the competitor's comment, and both buttons on a post that isn't a competitor's", async () => {
    api.data = {
      test_items: 0,
      engage: [row({ id: "risk", deal_risk: true, engaged_by: [{ name: "Srikrishnan Ganesan", company: "Rocketlane", kind: "competitor_comment", comment: "Congrats!" }] }), row({ id: "warm", high_intent: false, kind: "profile" })],
      thought_leadership: [],
    };
    show();
    const [risk, warm] = screen.getAllByRole("listitem");
    expect(within(risk).getByText("Deal risk")).toBeInTheDocument();
    expect(within(risk).getByText(/Congrats!/)).toBeInTheDocument();
    expect(within(risk).getByRole("link", { name: "Write comment" })).toHaveAttribute("href", "https://www.linkedin.com/feed/update/urn:li:activity:1/");
    expect(within(warm).queryByRole("link", { name: "Write comment" })).toBeNull();  // A competitor's post: engage with the person instead.
    expect(within(warm).getByRole("link", { name: "Open profile" })).toBeInTheDocument();
    await userEvent.click(within(risk).getByRole("button", { name: "Done" }));
    expect(api.done).toHaveBeenCalledWith("risk");
  });

  it("says a post is a competitor's only when it is one, not on someone's own post or a Sales Navigator item", () => {
    api.data = { test_items: 0, engage: [row({ id: "own" }), row({ id: "nav", kind: "profile" }), row({ id: "rival", competitor_post: true })], thought_leadership: [] };
    show();
    const [own, nav, rival] = screen.getAllByRole("listitem");
    expect(within(own).queryByText(/competitor's/)).toBeNull();
    expect(within(nav).queryByText(/competitor's/)).toBeNull();
    expect(within(rival).getByText(/The post is a competitor's/)).toBeInTheDocument();
  });

  it("offers to show test items only when an admin has some, and asks for them when it's switched on", async () => {
    api.data = { test_items: 2, engage: [], thought_leadership: [] };
    show();
    await userEvent.click(screen.getByRole("switch", { name: "Show test items" }));
    expect(api.asked).toHaveBeenLastCalledWith({ show_test: true }, expect.anything());
    expect(screen.getByText(/Show test items/)).toBeInTheDocument();
  });

  it("has no test switch for anyone else", () => {
    api.data = { test_items: 0, engage: [row({})], thought_leadership: [] };
    show();
    expect(screen.queryByRole("switch", { name: "Show test items" })).toBeNull();
  });

  it("shows nothing when there's nothing to engage on", () => {
    api.data = { test_items: 0, engage: [], thought_leadership: [] };
    show();
    expect(screen.queryByText("Engage on LinkedIn")).toBeNull();
  });
});
