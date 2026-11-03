import { afterEach, describe, expect, it } from "vitest";

import { pathIn, requestWorkspace, workspaceOfPath } from "./workspace";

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
  });
});
