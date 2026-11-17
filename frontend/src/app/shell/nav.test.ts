import { describe, expect, it } from "vitest";

import { FINANCE_NAV, MORE_PAGES, NAV, createActionsFor, isActive, navFor, preferRebuilt } from "./nav";

const accounts = NAV.flatMap((group) => group.items).find((item) => item.label === "Accounts")!;
const prospects = NAV.flatMap((group) => group.items).find((item) => item.label === "Prospects")!;
const pipeline = NAV.flatMap((group) => group.items).find((item) => item.label === "Pipeline")!;
const myDay = NAV.flatMap((group) => group.items).find((item) => item.label === "My day")!;
const ID = "7942d8bb-e078-4490-87dd-a3c2c8438b2e";

describe("shell navigation", () => {
  it("shows sourcing only to people who may review it, and hides the group when they can't see either", () => {
    const labels = (capabilities: string[]) => navFor((capability) => capabilities.includes(capability)).flatMap((group) => group.items.map((item) => item.label));
    expect(labels([])).not.toContain("Sales sourcing");
    expect(labels([])).not.toContain("Partner sourcing");
    expect(navFor(() => false).map((group) => group.label)).not.toContain("Sourcing");
    expect(labels(["review_sales_sourcing"])).toContain("Sales sourcing");
    expect(labels(["review_sales_sourcing"])).not.toContain("Partner sourcing");
    expect(labels(["review_partner_sourcing"])).not.toContain("Partner sourcing");
    expect(labels([])).toContain("Pipeline");
  });

  it("keeps Data room and Pricing in their own Tools group between Engage and Insights", () => {
    const groups = navFor(() => true);
    const labels = groups.map((group) => group.label);
    expect(labels.indexOf("Tools")).toBe(labels.indexOf("Engage") + 1);
    expect(labels.indexOf("Insights")).toBe(labels.indexOf("Tools") + 1);
    expect(groups.find((group) => group.label === "Tools")!.items.map((item) => item.to)).toEqual(["/data-room", "/pricing"]);
    expect(groups.find((group) => group.label === "Engage")!.items.map((item) => item.label)).toEqual(["Review & send", "Sequences", "Marketing inbound", "Events", "Approvals", "Event spend"]);
  });

  it("gives partner reps the Tools group between Engage and Insights, while Sales keeps its own paths", () => {
    const groups = navFor(() => true, "partner");
    const labels = groups.map((group) => group.label);
    expect(labels.indexOf("Tools")).toBe(labels.indexOf("Engage") + 1);
    expect(labels.indexOf("Insights")).toBe(labels.indexOf("Tools") + 1);
    expect(groups.find((group) => group.label === "Tools")!.items.map((item) => item.to)).toEqual(["/partners/data-room", "/partners/pricing"]);
    expect(navFor(() => true).find((group) => group.label === "Tools")!.items.map((item) => item.to)).toEqual(["/data-room", "/pricing"]);
  });

  it("lists partner pages only in Partnerships, Partner sourcing included (spec 46.1, 46.3)", () => {
    const partner = (capabilities: string[]) => navFor((capability) => capabilities.includes(capability), "partner").flatMap((group) => group.items);
    expect(partner(["review_partner_sourcing"]).map((item) => item.label)).toEqual(["My day", "Pipeline", "Meetings", "Accounts", "Prospects", "Partner sourcing", "Review & send", "Sequences", "Marketing inbound", "Data room", "Pricing", "Activity history", "My numbers", "Analytics", "Plan", "Training"]);
    expect(partner([]).map((item) => item.to)).toEqual(["/partners/my-day", "/partners/deals", "/partners/meetings", "/partners/accounts", "/partners/prospects", "/partners/review-send", "/partners/sequences", "/partners/marketing-inbound", "/partners/data-room", "/partners/pricing", "/partners/activity-history", "/partners/my-numbers", "/partners/analytics", "/partners/plan", "/training"]);
    expect(isActive(partner([])[1], `/partners/deals/${ID}`)).toBe(true);
  });

  it("sends everyone to the rebuilt Accounts, and classic account links to the account page", () => {
    expect(accounts.to).toBe("/accounts");
    expect(preferRebuilt(`/account-sourcing/${ID}`)).toBe(`/accounts/${ID}`);
    expect(preferRebuilt(`/companies/${ID}?tab=intel`)).toBe(`/accounts/${ID}`);
    expect(isActive(accounts, `/accounts/${ID}`)).toBe(true);
    expect(isActive(accounts, "/account-sourcing")).toBe(true);
  });

  it("sends everyone to the rebuilt Prospects pages, and classic prospect links to them", () => {
    expect(prospects.to).toBe("/prospects");
    expect(preferRebuilt(`/contacts/${ID}`)).toBe(`/prospects/${ID}`);
    expect(preferRebuilt(`/account-sourcing/contacts/${ID}`)).toBe(`/prospects/${ID}`);
    expect(isActive(prospects, `/prospects/${ID}`)).toBe(true);
    expect(isActive(prospects, "/prospecting")).toBe(true);
  });

  it("sends everyone to the rebuilt Pipeline, and classic deal links to the deal page", () => {
    expect(pipeline.to).toBe("/deals");
    expect(preferRebuilt(`/pipeline?deal=${ID}`)).toBe(`/deals/${ID}`);
    expect(preferRebuilt(`/pipeline?stage=demo_done&deal=${ID}`)).toBe(`/deals/${ID}`);
    expect(preferRebuilt(`/deals/${ID}`)).toBe(`/deals/${ID}`);
    expect(preferRebuilt("/pipeline?stalled=1")).toBe("/deals?stalled=1");
    expect(isActive(pipeline, `/deals/${ID}`)).toBe(true);
  });

  it("highlights Prospects, not Accounts, on a prospect record", () => {
    expect(isActive(prospects, `/account-sourcing/contacts/${ID}`)).toBe(true);
    expect(isActive(accounts, `/account-sourcing/contacts/${ID}`)).toBe(false);
  });

  it("no longer offers company search: Sales Sourcing finds accounts now", () => {
    expect(createActionsFor(true).some((action) => action.to === "/accounts/find")).toBe(false);
  });

  it("opens Tasks from My day: My day carries the due badge and stays lit on Tasks, which search still finds", () => {
    expect(NAV[0].items[0]).toBe(myDay);
    expect(myDay.badge).toBe("due");
    expect(isActive(myDay, "/tasks")).toBe(true);
    expect(NAV.flatMap((group) => group.items).some((item) => item.to === "/tasks")).toBe(false);
    expect(MORE_PAGES.map((item) => item.to)).toContain("/tasks");
  });

  it("shows Marketing inbound in everyone's sidebar, the marketing role's included (main stopped hiding it from them)", () => {
    const marketing = NAV.flatMap((group) => group.items).find((item) => item.to === "/marketing-inbound");
    expect(marketing?.label).toBe("Marketing inbound");
    expect(isActive(marketing!, "/marketing-inbound")).toBe(true);
    expect(isActive(marketing!, "/marketing-dashboard")).toBe(false);
  });

  it("puts the Marketing dashboard under Insights, for everyone who sees Marketing inbound", () => {
    const insights = NAV.find((group) => group.label === "Insights");
    const dashboard = insights?.items.find((item) => item.to === "/marketing-dashboard");
    expect(dashboard?.label).toBe("Marketing dashboard");
    expect(dashboard?.capability).toBeUndefined();
    expect(isActive(dashboard!, "/marketing-dashboard")).toBe(true);
  });
});

describe("the Marketing menu", () => {
  it("lists the dashboard as home, the inbox and Training, lighting only the page on screen", () => {
    const items = navFor(() => true, "marketing").flatMap((group) => group.items);
    expect(items.map((item) => item.to)).toEqual(["/marketing/my-day", "/marketing/tasks", "/marketing", "/marketing/calendar", "/marketing/inbound", "/marketing/control", "/marketing/review", "/marketing/review-send", "/marketing/campaigns", "/marketing/sequences", "/marketing/backlog", "/marketing/community", "/marketing/directories", "/marketing/press-targets", "/marketing/replies", "/marketing/tier1-report", "/events", "/events/during", "/approvals", "/events/spend", "/marketing/permissions", "/marketing/advocacy-asks", "/marketing/expansion", "/marketing/approved-facts", "/marketing/competitor-claims", "/training"]);
    expect(isActive(items[0], "/marketing/my-day")).toBe(true);
    expect(isActive(items[0], "/marketing/tasks")).toBe(false); // Tasks has its own entry now, so each lights only itself
    expect(isActive(items[1], "/marketing/tasks")).toBe(true);
    expect(isActive(items[2], "/marketing")).toBe(true);
    expect(isActive(items[2], "/marketing/inbound")).toBe(false);
    expect(isActive(items[3], "/marketing/calendar")).toBe(true);
    expect(isActive(items[4], "/marketing/inbound")).toBe(true);
    expect(isActive(items[5], "/marketing/control/be-found")).toBe(true);
    expect(isActive(items[7], "/marketing/review-send")).toBe(true);
    expect(isActive(items[9], "/marketing/sequences")).toBe(true);
    expect(isActive(items[10], "/marketing/backlog")).toBe(true);
    expect(isActive(items[11], "/marketing/community")).toBe(true);
    expect(isActive(items[12], "/marketing/directories")).toBe(true);
    expect(isActive(items[13], "/marketing/press-targets")).toBe(true);
    expect(isActive(items[14], "/marketing/replies")).toBe(true);
    expect(isActive(items[15], "/marketing/tier1-report")).toBe(true);
    expect(isActive(items[16], "/events/12000000-0000-4000-8000-000000000301")).toBe(true);
    expect(isActive(items[16], "/events/during")).toBe(false); // Booth capture lights alone
    expect(items[17].label).toBe("Booth capture");
    expect(isActive(items[17], "/events/during")).toBe(true);
    // One Customers group holds Permissions, Advocacy asks, Expansion, Approved facts and Competitor claims.
    expect(navFor(() => true, "marketing").filter((group) => group.label === "Customers").map((group) => group.items.map((item) => item.label))).toEqual([["Permissions", "Advocacy asks", "Expansion", "Approved facts", "Competitor claims"]]);
  });
});

describe("every workspace has a menu", () => {
  it("has a nav per registered workspace, with no empty group and no sales-only item outside Sales", async () => {
    const { WORKSPACE_IDS } = await import("@/shared/session/workspace");
    const { PARTNER_NAV } = await import("./nav");
    const salesOnly = new Set(["/pipeline", "/accounts", "/sales-sourcing", "/data-room", "/pricing", "/marketing-inbound", "/marketing-dashboard", "/sales-analytics", "/sales-review", "/plan"]);
    for (const id of WORKSPACE_IDS) {
      const groups = navFor(() => true, id);
      expect(Array.isArray(groups)).toBe(true);
      for (const group of groups) expect(group.items.length).toBeGreaterThan(0);
      if (id !== "sales") for (const item of groups.flatMap((group) => group.items)) expect(salesOnly.has(item.to)).toBe(false);
    }
    expect(PARTNER_NAV.length).toBeGreaterThan(0);
  });
});

describe("the Approvals menu item", () => {
  const items = (capabilities: string[], workspace: "sales" | "partner" | "marketing" = "sales") => navFor((capability) => capabilities.includes(capability), workspace).flatMap((group) => group.items.map((item) => item.label));

  it("is offered to Finance, the people who run events and who set them up, and no one else", () => {
    expect(items(["view_event_finance"])).toContain("Approvals");
    expect(items(["manage_events"])).toContain("Approvals");
    expect(items(["manage_sourcing"])).toContain("Approvals");
    expect(items([])).not.toContain("Approvals");
    expect(items(["review_sales_sourcing", "work_event_leads"])).not.toContain("Approvals");
    expect(navFor(() => true).flatMap((group) => group.items.map((item) => item.to))).toContain("/approvals");
  });

  it("sits beside Events in Sales and Marketing and not in Partnerships, and takes nothing else away", () => {
    for (const workspace of ["sales", "marketing"] as const) {
      const labels = items(["manage_events"], workspace);
      expect(labels.indexOf("Approvals")).toBe(labels.indexOf("Events") + 1);
    }
    expect(items(["manage_events"], "partner")).not.toContain("Approvals");
    // Everything a rep saw before is still there, in the same order.
    expect(items([])).toEqual(["My day", "Pipeline", "Meetings", "Accounts", "Prospects", "Review & send", "Sequences", "Marketing inbound", "Events", "Data room", "Pricing", "Analytics", "Sales plan", "Activity history", "Marketing dashboard"]);
  });

  it("is, with Event spend, the only item a Finance account's menu holds", () => {
    expect(FINANCE_NAV.flatMap((group) => group.items.map((item) => item.to))).toEqual(["/approvals", "/events/spend"]);
  });

  it("lights Event spend on its own page and not Events", () => {
    const all = navFor(() => true).flatMap((group) => group.items);
    const events = all.find((item) => item.label === "Events")!;
    const spend = all.find((item) => item.label === "Event spend")!;
    expect(isActive(spend, "/events/spend")).toBe(true);
    expect(isActive(events, "/events/spend")).toBe(false);
    expect(isActive(events, "/events/abc")).toBe(true);
  });

  it("offers Event spend to the same people as Approvals, right after it", () => {
    for (const capability of ["view_event_finance", "manage_events", "manage_sourcing"]) {
      const labels = items([capability]);
      expect(labels.indexOf("Event spend")).toBe(labels.indexOf("Approvals") + 1);
    }
    expect(items([])).not.toContain("Event spend");
    expect(items(["manage_events"], "partner")).not.toContain("Event spend");
  });
});


describe("Booth capture in the Marketing menu", () => {
  const labels = (capabilities: string[]) => navFor((c) => capabilities.includes(c), "marketing").flatMap((g) => g.items.map((i) => i.label));
  it("is offered to people who may capture event leads, right after Events, and to no one else", () => {
    const withIt = labels(["work_event_leads"]);
    expect(withIt.indexOf("Booth capture")).toBe(withIt.indexOf("Events") + 1);
    expect(labels([])).not.toContain("Booth capture");
    expect(labels(["manage_events"])).not.toContain("Booth capture");
  });
  it("is not in Sales' marketing view or Partnerships", () => {
    expect(navFor(() => true, "sales", "marketing").flatMap((g) => g.items.map((i) => i.label))).not.toContain("Booth capture");
    expect(navFor(() => true, "partner").flatMap((g) => g.items.map((i) => i.label))).not.toContain("Booth capture");
  });
});
