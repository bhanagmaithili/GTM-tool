import { afterEach, describe, expect, it, vi } from "vitest";

import { WORKSPACES, WORKSPACE_IDS, asWorkspace, offeredWorkspaces, pathIn, requestWorkspace, setWorkingIn, workspaceOfPath } from "./workspace";

describe("workspaces", () => {
  afterEach(() => window.history.replaceState(null, "", "/"));

  it("tells a page's workspace from its path, and leaves shared pages to the one someone's in", () => {
    expect(workspaceOfPath("/partners/deals/1")).toBe("partner");
    expect(workspaceOfPath("/partner-sourcing")).toBe("partner");
    expect(workspaceOfPath("/deals")).toBe("sales");
    expect(workspaceOfPath("/prospects/1")).toBe("sales");
    expect(workspaceOfPath("/settings/pipeline")).toBeNull();
    expect(workspaceOfPath("/partnersx")).toBeNull();
  });

  it("gives Pricing a Partnerships version at /partners/pricing, and Sales' own path stays Sales", () => {
    expect(workspaceOfPath("/pricing")).toBe("sales");
    expect(workspaceOfPath("/partners/pricing")).toBe("partner");
    expect(pathIn("partner", "/pricing")).toBe("/partners/pricing");
    expect(pathIn("sales", "/partners/pricing")).toBe("/pricing");
  });

  it("asks the API for Partnerships only from /partners/ pages", () => {
    window.history.replaceState(null, "", "/partners/deals");
    expect(requestWorkspace()).toBe("partner");
    // Who someone is and may do is the same everywhere, so a /partners/ page can send them back to Sales.
    expect(requestWorkspace("/api/v2/me")).toBe("sales");
    expect(requestWorkspace("/api/v2/me/preferences/workspace.last")).toBe("sales");
    expect(requestWorkspace("/api/v2/deals")).toBe("partner");
    window.history.replaceState(null, "", "/partner-sourcing");
    expect(requestWorkspace()).toBe("sales");
    window.history.replaceState(null, "", "/deals");
    expect(requestWorkspace()).toBe("sales");
  });

  it("moves a page between workspaces when it has a partner version", () => {
    expect(pathIn("partner", "/deals/1?tab=cycle")).toBe("/partners/deals/1?tab=cycle");
    expect(pathIn("partner", "/settings")).toBe("/settings");
    expect(pathIn("sales", "/partners/deals/1")).toBe("/deals/1");
    expect(pathIn("sales", "/accounts")).toBe("/accounts");
    // Prospects, Review & send and Sequences have a Partnerships version (spec 46.3, 46.8).
    expect(pathIn("partner", "/prospects/1")).toBe("/partners/prospects/1");
    expect(pathIn("partner", "/review-send")).toBe("/partners/review-send");
    expect(pathIn("partner", "/sequences/2")).toBe("/partners/sequences/2");
    expect(pathIn("partner", "/my-day")).toBe("/partners/my-day");
    expect(pathIn("partner", "/plan")).toBe("/plan");
    expect(pathIn("partner", "/data-room")).toBe("/partners/data-room");
    expect(pathIn("sales", "/partners/data-room")).toBe("/data-room");
    expect(workspaceOfPath("/partners/data-room")).toBe("partner");
    expect(workspaceOfPath("/data-room")).toBe("sales");
  });

  it("sends the bell and Inbox calls for the workspace someone is working in, even from a shared page", () => {
    window.history.replaceState(null, "", "/inbox");
    setWorkingIn("partner");
    expect(requestWorkspace("/api/v2/inbox/counts")).toBe("partner");
    expect(requestWorkspace("/api/v2/inbox?box=action")).toBe("partner");
    expect(requestWorkspace("/api/v2/deals")).toBe("sales");
    setWorkingIn("sales");
    expect(requestWorkspace("/api/v2/inbox/counts")).toBe("sales");
  });

  it("sends the sidebar's number badges for the workspace someone is working in, so a partner user on Settings never sees Sales counts", () => {
    window.history.replaceState(null, "", "/settings");
    setWorkingIn("partner");
    for (const url of ["/api/v2/my-day/count?tz=UTC", "/api/v2/outreach/review/count?tz=UTC", "/api/v2/deal-cycle/review/count"]) expect(requestWorkspace(url)).toBe("partner");
    setWorkingIn("sales");
    for (const url of ["/api/v2/my-day/count?tz=UTC", "/api/v2/outreach/review/count?tz=UTC", "/api/v2/deal-cycle/review/count"]) expect(requestWorkspace(url)).toBe("sales");
  });

  it("sends the inbox calls for the person's home workspace on a fresh load of a shared page", async () => {
    vi.resetModules();
    const fresh = await import("./workspace");
    window.history.replaceState(null, "", "/inbox");
    expect(fresh.requestWorkspace("/api/v2/inbox/counts")).toBe("sales");
    expect(fresh.requestWorkspace("/api/v2/assistant/chat")).toBe("sales");
    fresh.setHomeWorkspace("partner");
    // No workspace page has been opened in this tab yet, so only the home workspace says where they are.
    expect(fresh.requestWorkspace("/api/v2/inbox/counts")).toBe("partner");
    // Zippy too: on a shared page (here Training) it answers in the workspace the person is working in.
    window.history.replaceState(null, "", "/training");
    expect(fresh.requestWorkspace("/api/v2/assistant/chat")).toBe("partner");
    expect(fresh.requestWorkspace("/api/v2/deals")).toBe("sales");
  });

  it("knows the marketing workspace by its /marketing root, and not the sales marketing pages", () => {
    expect(workspaceOfPath("/marketing")).toBe("marketing");
    expect(workspaceOfPath("/marketing/campaigns/1")).toBe("marketing");
    expect(workspaceOfPath("/marketing-inbound")).toBe("sales");
    expect(workspaceOfPath("/marketingx")).toBeNull();
  });

  it("sends X-Workspace's workspace for /marketing/ pages and never for sales", () => {
    window.history.replaceState(null, "", "/marketing/campaigns");
    expect(requestWorkspace()).toBe("marketing");
    expect(requestWorkspace("/api/v2/campaigns")).toBe("marketing");
    expect(requestWorkspace("/api/v2/me")).toBe("sales");
    window.history.replaceState(null, "", "/marketing-inbound");
    expect(requestWorkspace()).toBe("sales");
  });

  it("round-trips a path through the marketing root", () => {
    expect(WORKSPACES.marketing.root).toBe("/marketing");
    // Marketing mirrors no sales page yet, so a sales path stays; a marketing path goes back to a bare path.
    expect(pathIn("marketing", "/deals/1")).toBe("/deals/1");
    expect(pathIn("sales", "/marketing/campaigns")).toBe("/campaigns");
    expect(pathIn("sales", "/marketing")).toBe("/");
    expect(pathIn("sales", pathIn("partner", "/deals/1"))).toBe("/deals/1");
  });

  it("lists offered workspaces in registry order and falls back to sales", () => {
    expect(offeredWorkspaces(["marketing", "sales"])).toEqual(["sales", "marketing"]);
    expect(offeredWorkspaces(undefined)).toEqual([]);
    expect(asWorkspace("marketing")).toBe("marketing");
    expect(asWorkspace("nope")).toBe("sales");
    expect(WORKSPACE_IDS).toEqual(["sales", "partner", "marketing"]);
  });
});
