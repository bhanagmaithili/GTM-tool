import { describe, expect, it } from "vitest";

import { NAV, navFor } from "./nav";
import { isMarketingRole, marketingRedirect } from "./marketingFence";

describe("what a marketing person sees of Sales", () => {
  it("lists only Accounts, Prospects, Marketing inbound, the Marketing dashboard and the Tools in the Sales menu", () => {
    for (const role of ["marketing", "marketing_head"]) {
      expect(navFor(() => true, "sales", role).flatMap((group) => group.items).map((item) => item.to)).toEqual(["/accounts", "/prospects", "/marketing-inbound", "/data-room", "/pricing", "/marketing-dashboard"]);
    }
  });

  it("leaves everyone else's Sales menu whole, and the Marketing menu alone", () => {
    const everyone = navFor(() => true, "sales", "ae").flatMap((group) => group.items).map((item) => item.to);
    expect(everyone).toEqual(navFor(() => true, "sales").flatMap((group) => group.items).map((item) => item.to));
    expect(everyone.length).toBeGreaterThan(10);
    expect(NAV.flatMap((group) => group.items).length).toBeGreaterThan(10);
    expect(navFor(() => true, "marketing", "marketing").flatMap((group) => group.items).map((item) => item.to)).toContain("/marketing/my-day");
    expect(isMarketingRole("admin")).toBe(false);
  });

  it("sends a marketing person off a Sales page that isn't theirs, to its Marketing version where there is one", () => {
    expect(marketingRedirect("/my-day")).toBe("/marketing/my-day");
    expect(marketingRedirect("/tasks")).toBe("/marketing/my-day");
    for (const page of ["/deals", "/deals/1", "/meetings", "/review-send", "/sequences", "/sequences/1", "/sales-analytics", "/sales-review", "/plan", "/activity-history", "/day-review", "/ownership-health", "/sales-sourcing"]) {
      expect(marketingRedirect(page), page).toBe("/marketing");
    }
  });

  it("leaves the read-only views and the shared pages open", () => {
    for (const page of ["/", "/data-room", "/pricing", "/marketing-inbound", "/marketing-dashboard", "/accounts", "/accounts/1", "/prospects", "/prospects/1", "/content-approval", "/marketing", "/marketing/my-day", "/events", "/events/spend", "/events/during", "/events/1/during", "/approvals", "/approvals/1", "/training", "/settings/team", "/inbox", "/partners/deals"]) {
      expect(marketingRedirect(page), page).toBeNull();
    }
  });
});
