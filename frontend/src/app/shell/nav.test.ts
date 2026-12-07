import { describe, expect, it } from "vitest";

import { FINANCE_NAV, MORE_PAGES, NAV, createActionsFor, activePage, isActive, navFor, preferRebuilt } from "./nav";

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
    expect(groups.find((group) => group.label === "Tools")!.items.map((item) => item.to)).toEqual(["/data-room", "/pricing", "/share-kit"]);
    expect(groups.find((group) => group.label === "Engage")!.items.map((item) => item.label)).toEqual(["Review & send", "Sequences", "Marketing inbound", "Events", "Approvals", "Event spend"]);
  });

  it("gives partner reps the Tools group between Engage and Insights, while Sales keeps its own paths", () => {
    const groups = navFor(() => true, "partner");
    const labels = groups.map((group) => group.label);
    expect(labels.indexOf("Tools")).toBe(labels.indexOf("Engage") + 1);
    expect(labels.indexOf("Insights")).toBe(labels.indexOf("Tools") + 1);
    expect(groups.find((group) => group.label === "Tools")!.items.map((item) => item.to)).toEqual(["/partners/data-room", "/partners/pricing"]);
    expect(navFor(() => true).find((group) => group.label === "Tools")!.items.map((item) => item.to)).toEqual(["/data-room", "/pricing", "/share-kit"]);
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

describe("the Marketing menu (X-12)", () => {
  const items = (can: (c: string) => boolean = () => true) => navFor(can, "marketing").flatMap((group) => group.items);
  const has = (...caps: string[]) => (c: string) => caps.includes(c);

  it("is ten items for someone who can open everything (Content, and Workflows for marketing admins), then Finance", () => {
    const groups = navFor(() => true, "marketing");
    expect(groups[0].items.map((item) => item.label)).toEqual(["My day", "Plan", "Content", "Leads", "Events", "ABM", "Customers & advocacy", "Control panel", "Workflows", "Funnel & pipeline"]);
    expect(groups[1]).toMatchObject({ label: "Finance" });
    expect(groups[1].items.map((item) => item.to)).toEqual(["/approvals", "/events/spend"]);
  });

  it("keeps every existing route reachable: each old item is the first path of an item or sits in its `also`", () => {
    const reachable = new Set(items().flatMap((item) => [item.to, ...(item.also ?? [])]));
    for (const path of ["/marketing/my-day", "/marketing", "/marketing/calendar", "/marketing/inbound", "/marketing/control", "/marketing/community", "/marketing/replies", "/marketing/tier1-report", "/events", "/events/during", "/approvals", "/events/spend", "/marketing/permissions", "/marketing/advocacy-asks", "/marketing/expansion", "/marketing/approved-facts", "/marketing/backlog", "/marketing/competitor-claims"]) expect(reachable.has(path)).toBe(true);
  });

  it("has no Tasks, Insights heading or Training item: Tasks is a My day tab, Training is the sidebar's own row", () => {
    expect(items().map((item) => item.label)).not.toContain("Tasks");
    expect(items().map((item) => item.label)).not.toContain("Training");
    expect(navFor(() => true, "marketing").map((group) => group.label)).not.toContain("Insights");
  });

  it("shows an item only to someone who can open it: Control panel needs marketing_admin, Finance needs view_event_finance", () => {
    expect(items(() => false).map((item) => item.label)).not.toContain("Control panel");
    expect(items(has("marketing_admin")).map((item) => item.label)).toContain("Control panel");
    expect(navFor(() => false, "marketing").map((group) => group.label)).not.toContain("Finance");
    expect(navFor(has("view_event_finance"), "marketing").map((group) => group.label)).toContain("Finance");
  });

  it("lights an item on every page of its hub, and the Funnel item only on /marketing", () => {
    const by = (label: string) => items().find((item) => item.label === label)!;
    expect(isActive(by("My day"), "/marketing/my-day")).toBe(true);
    expect(isActive(by("Events"), "/events/12000000-0000-4000-8000-000000000301")).toBe(true);
    expect(isActive(by("Events"), "/events/spend")).toBe(true);
    expect(isActive(by("Events"), "/events/during")).toBe(true);
    expect(isActive(by("Leads"), "/marketing/replies")).toBe(true);
    expect(isActive(by("Customers & advocacy"), "/marketing/permissions")).toBe(true);
    expect(isActive(by("Control panel"), "/marketing/control/be-found")).toBe(true);
    expect(isActive(by("Funnel & pipeline"), "/marketing")).toBe(true);
    expect(isActive(by("Funnel & pipeline"), "/marketing/inbound")).toBe(false);
  });

  it("leaves Sales and Partnerships exactly as they were", () => {
    expect(navFor(() => true, "sales").flatMap((group) => group.items.map((item) => item.label))).toContain("Marketing inbound");
    expect(navFor(() => true, "partner").flatMap((group) => group.items.map((item) => item.label))).toContain("Marketing inbound");
    expect(isActive(navFor(() => true, "sales").flatMap((g) => g.items).find((item) => item.label === "Events")!, "/events/spend")).toBe(false); // Sales' own special case
  });
});

describe("every workspace has a menu", () => {
  it("has a nav per registered workspace, with no empty group and no sales-only item outside Sales", async () => {
    const { WORKSPACE_IDS } = await import("@/shared/session/workspace");
    const { PARTNER_NAV } = await import("./nav");
    const salesOnly = new Set(["/pipeline", "/accounts", "/sales-sourcing", "/data-room", "/pricing", "/share-kit", "/marketing-inbound", "/marketing-dashboard", "/sales-analytics", "/sales-review", "/plan"]);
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

  it("sits beside Events in Sales (Marketing has it as a tab of its Events item) and not in Partnerships, and takes nothing else away", () => {
    const labels = items(["manage_events"], "sales");
    expect(labels.indexOf("Approvals")).toBe(labels.indexOf("Events") + 1);
    expect(items(["manage_events"], "partner")).not.toContain("Approvals");
    // Everything a rep saw before is still there, in the same order.
    expect(items([])).toEqual(["My day", "Pipeline", "Meetings", "Accounts", "Prospects", "Review & send", "Sequences", "Marketing inbound", "Events", "Data room", "Pricing", "Share kit", "Analytics", "Sales plan", "Activity history", "Marketing dashboard"]);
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


describe("Booth capture", () => {
  it("is a tab of the Marketing Events item, not a menu item, and is not in Sales' marketing view or Partnerships", () => {
    expect(navFor(() => true, "marketing").flatMap((g) => g.items.map((i) => i.label))).not.toContain("Booth capture");
    expect(navFor(() => true, "sales", "marketing").flatMap((g) => g.items.map((i) => i.label))).not.toContain("Booth capture");
    expect(navFor(() => true, "partner").flatMap((g) => g.items.map((i) => i.label))).not.toContain("Booth capture");
  });
});

describe("the new Marketing menu (spec section 1), for everyone on the Marketing menu, each entry by their own rights", () => {
  const everything = () => true;
  const full = { new_menu: true, content: ["plan", "research", "publish"], workflows: true, demand_gen: ["overview", "campaigns", "lead_scoring", "data_health", "budget", "send"] };
  type Menu = import("@/shared/api/generated/model").ContentPlanMenu;
  const groups = (menu: Menu | null, role = "marketing") => navFor(everything, "marketing", role, menu);
  const labels = (menu: Menu | null, role = "marketing") => groups(menu, role).flatMap((g) => g.items.map((i) => i.label));
  const today = labels(null);
  const named = (menu: Menu, label: string) => groups(menu).find((g) => g.label === label);

  it("lists My day, then CONTENT and WORKFLOWS as headers with their pages under them, then Events and Leads, then the Previous menu", () => {
    const g = groups(full, "marketing_head");
    expect(g.map((x) => x.label ?? x.items.map((i) => i.label).join("+"))).toEqual(["My day", "Content", "Demand gen", "Workflows", "Organic and AEO", "Events+Leads", "Previous menu", "Finance"]);
    expect(g[1].header).toBe(true);
    expect(g[1].items.map((i) => i.label)).toEqual(["Review and publish", "Plan", "Research"]); // three entries: where the work waits, then Plan, then Research
    expect(g[1].to).toBe("/marketing/pieces?tab=review"); // clicking Content lands on the work waiting on me
    expect(g[1].items.every((i) => i.plain)).toBe(true);
    expect(g[1].items.map((i) => i.to)).toEqual(["/marketing/pieces", "/marketing/content/plan", "/marketing/content/research"]);
    expect(g[2].items.map((i) => i.label)).toEqual(["Overview", "Campaigns and spend", "Lead scoring", "Send to platforms", "Budget and approvals", "Data health"]); // Demand gen, in the order the work goes
    expect(g[3].items.map((i) => i.label)).toEqual(["Channels", "Goals", "Connections"]);
    expect(g[4].header).toBe(true);
    expect(g[4].items.map((i) => [i.label, i.to])).toEqual([["AI answers", "/marketing/organic/ai-answers"], ["Site audit", "/marketing/organic/site-audit"]]); // for everyone with the Marketing menu
    expect(g[6].items.map((i) => i.label)).toEqual(expect.arrayContaining(["Plan (previous)", "ABM", "Customers & advocacy", "Control panel", "Funnel & pipeline"]));
    expect(g[6].items.map((i) => i.label)).not.toContain("Plan");
  });

  it("shows each person only the pages they may open: Harika Pieces and Plan; Vinay Pieces and Research; neither sees Workflows, both read Demand gen but only a sender sees Send to platforms", () => {
    const harika: Menu = { new_menu: true, content: ["plan", "publish"], workflows: false, demand_gen: ["overview", "campaigns", "lead_scoring", "data_health", "budget"] };
    expect(named(harika, "Demand gen")?.items.map((i) => i.label)).toEqual(["Overview", "Campaigns and spend", "Lead scoring", "Budget and approvals", "Data health"]);
    expect(named(harika, "Content")?.items.map((i) => i.label)).toEqual(["Review and publish", "Plan"]);
    expect(named(harika, "Workflows")).toBeUndefined();
    expect(groups(harika).find((g) => g.label === "Previous menu")?.items.map((i) => i.label)).toEqual(expect.arrayContaining(["Plan (previous)"]));
    const vinay: Menu = { new_menu: true, content: ["research"], workflows: false };
    expect(named(vinay, "Content")?.items.map((i) => i.label)).toEqual(["Review and publish", "Research"]);
  });

  it("leaves a group out when someone may open none of its pages, and keeps the rest", () => {
    const g = groups({ new_menu: true, content: [], workflows: false });
    expect(g.map((x) => x.label ?? "items")).toEqual(["items", "Organic and AEO", "items", "Previous menu", "Finance"]);  // Organic and AEO is for everyone with the Marketing menu
    expect(g[2].items.map((i) => i.label)).toEqual(["Events", "Leads"]);
  });

  it("lights the one page whose address matches best (Goals alone, not Channels too; a channel's setup lights Channels)", () => {
    const items = named(full, "Workflows")!.items;
    expect(activePage(named(full, "Demand gen")!.items, "/marketing/workflows/lead-scoring")?.label).toBe("Lead scoring");
    expect(activePage(items, "/marketing/workflows/goals")?.label).toBe("Goals");
    expect(activePage(items, "/marketing/workflows/channels/abc")?.label).toBe("Channels");
    expect(activePage(items, "/marketing/workflows")?.label).toBe("Channels");
    expect(activePage(items, "/marketing/content/plan")).toBeNull();
  });

  it("leaves everyone else on today's menu exactly, however the answer came back", () => {
    expect(labels({ new_menu: false, content: [], workflows: false })).toEqual(today);
    expect(labels(undefined as never)).toEqual(today);
    expect(today).toContain("Control panel");
    expect(navFor(everything, "sales", "marketing_head", full)).toEqual(navFor(everything, "sales", "marketing_head"));
  });
});
