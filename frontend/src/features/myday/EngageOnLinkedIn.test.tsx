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
    expect(within(warm).getByRole("link", { name: "Open link" })).toBeInTheDocument();  // Its Sales Navigator page: no profile of their own is known.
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

  it("never shows a Sales Navigator address under Open profile, and shows both buttons when a profile is known", () => {
    const lead = "https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH";
    api.data = {
      test_items: 0,
      engage: [row({ id: "nav", kind: "profile", person_url: lead, post_url: null }), row({ id: "both", kind: "profile", person_url: lead, post_url: null, profile_url: "https://www.linkedin.com/in/jo-lee/" })],
      thought_leadership: [],
    };
    show();
    const [nav, both] = screen.getAllByRole("listitem");
    expect(within(nav).getByRole("link", { name: "Open link" })).toHaveAttribute("href", lead);
    expect(within(nav).queryByRole("link", { name: "Open profile" })).toBeNull();
    expect(within(both).getByRole("link", { name: "Open link" })).toHaveAttribute("href", lead);
    expect(within(both).getByRole("link", { name: "Open profile" })).toHaveAttribute("href", "https://www.linkedin.com/in/jo-lee/");
  });

  it("keeps Write comment on a post, with Open profile beside it and no second link to the post", () => {
    api.data = { test_items: 0, engage: [row({ id: "post", profile_url: "https://www.linkedin.com/in/jo-lee/" })], thought_leadership: [] };
    show();
    const [item] = screen.getAllByRole("listitem");
    expect(within(item).getByRole("link", { name: "Write comment" })).toBeInTheDocument();
    expect(within(item).getByRole("link", { name: "Open profile" })).toBeInTheDocument();
    expect(within(item).queryByRole("link", { name: "Open link" })).toBeNull();
  });

  it("gives a company alert Open company when its LinkedIn page is known, and Open link only when it isn't", () => {
    const sales = "https://www.linkedin.com/sales/company/123";
    api.data = {
      test_items: 0,
      engage: [row({ id: "known", kind: "account", person_name: null, person_url: sales, post_url: null, company_page_url: "https://www.linkedin.com/company/teciem/" }), row({ id: "unknown", kind: "account", person_name: null, person_url: sales, post_url: null })],
      thought_leadership: [],
    };
    show();
    const [known, unknown] = screen.getAllByRole("listitem");
    expect(within(known).getByRole("link", { name: "Open company" })).toHaveAttribute("href", "https://www.linkedin.com/company/teciem/");
    expect(within(known).getByRole("link", { name: "Open link" })).toHaveAttribute("href", sales);
    expect(within(unknown).queryByRole("link", { name: "Open company" })).toBeNull();
    expect(within(unknown).getByRole("link", { name: "Open link" })).toHaveAttribute("href", sales);
  });

  it("says a profile link was found by search, and says nothing for one the CRM already had", () => {
    api.data = { test_items: 0, engage: [row({ id: "found", kind: "profile", post_url: null, profile_url: "https://www.linkedin.com/in/jo-lee/", profile_found: true }), row({ id: "known", kind: "profile", post_url: null, profile_url: "https://www.linkedin.com/in/al-ray/" })], thought_leadership: [] };
    show();
    const [found, known] = screen.getAllByRole("listitem");
    expect(within(found).getByText("found by search")).toBeInTheDocument();
    expect(within(found).getByRole("link", { name: "Open profile" })).toHaveAttribute("href", "https://www.linkedin.com/in/jo-lee/");
    expect(within(known).queryByText("found by search")).toBeNull();
  });
});
