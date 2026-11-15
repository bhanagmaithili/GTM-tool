import { afterEach, describe, expect, it } from "vitest";

import { setWorkingIn } from "./workspace";
import { personHref, workspaceHref } from "./workspaceHref";

const at = (path: string) => window.history.pushState({}, "", path);

describe("a new-tab person link keeps the workspace it was clicked in", () => {
  afterEach(() => at("/"));

  it("on a Partnerships page it points at the Partnerships person page", () => {
    at("/partners/review-send");
    expect(personHref("p1")).toBe("/partners/prospects/p1");
    expect(personHref("p1", "activity")).toBe("/partners/prospects/p1?tab=activity");
  });

  it("on a Sales page the path is unchanged", () => {
    at("/review-send");
    expect(personHref("p1")).toBe("/prospects/p1");
    expect(personHref("p1", "activity")).toBe("/prospects/p1?tab=activity");
  });

  it("on a shared page it follows the workspace the person is working in", () => {
    at("/inbox");
    setWorkingIn("sales");
    expect(workspaceHref("/prospects/p1")).toBe("/prospects/p1");
    setWorkingIn("partner");
    expect(workspaceHref("/prospects/p1")).toBe("/partners/prospects/p1");
    setWorkingIn("sales");
  });

  it("on a Marketing page it keeps the Marketing root for pages Marketing mirrors, and leaves others", () => {
    at("/marketing/campaigns");
    // Marketing mirrors no sales page yet, so a person link stays the sales path rather than a dead /marketing one.
    expect(personHref("p1")).toBe("/prospects/p1");
    setWorkingIn("marketing");
    at("/inbox");
    expect(workspaceHref("/prospects/p1")).toBe("/prospects/p1");
    setWorkingIn("sales");
  });

  it("keeps the /marketing root on a Marketing page's own paths", () => {
    at("/marketing");
    expect(workspaceHref("/marketing/inbound")).toBe("/marketing/inbound");
  });
});
