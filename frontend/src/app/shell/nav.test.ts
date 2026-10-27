import { describe, expect, it } from "vitest";

import { MORE_PAGES, NAV, hrefFor, isActive, isRebuiltPath, preferRebuilt } from "./nav";

const accounts = NAV.flatMap((group) => group.items).find((item) => item.label === "Accounts")!;
const prospects = NAV.flatMap((group) => group.items).find((item) => item.label === "Prospects")!;
const pipeline = NAV.flatMap((group) => group.items).find((item) => item.label === "Pipeline")!;
const myDay = NAV.flatMap((group) => group.items).find((item) => item.label === "My day")!;
const ID = "7942d8bb-e078-4490-87dd-a3c2c8438b2e";

describe("shell navigation", () => {
  it("sends Accounts to the rebuilt page only for users on its pilot", () => {
    expect(hrefFor(accounts, [])).toBe("/account-sourcing");
    expect(hrefFor(accounts, ["accounts_v2"])).toBe("/accounts");
  });

  it("opens search results for accounts in the rebuilt record when on the pilot", () => {
    expect(preferRebuilt(`/account-sourcing/${ID}`, ["accounts_v2"])).toBe(`/accounts/${ID}`);
    expect(preferRebuilt(`/account-sourcing/${ID}`, [])).toBe(`/account-sourcing/${ID}`);
    // A prospect record under /account-sourcing/contacts is not an account.
    expect(preferRebuilt(`/account-sourcing/contacts/${ID}`, ["accounts_v2"])).toBe(`/prospects/${ID}`);
  });

  it("sends everyone to the rebuilt Prospects pages, and classic prospect links to them", () => {
    expect(hrefFor(prospects, [])).toBe("/prospects");
    expect(preferRebuilt(`/contacts/${ID}`, [])).toBe(`/prospects/${ID}`);
    expect(preferRebuilt(`/account-sourcing/contacts/${ID}`, ["accounts_v2"])).toBe(`/prospects/${ID}`);
    expect(isActive(prospects, `/prospects/${ID}`, [])).toBe(true);
    expect(isActive(prospects, "/prospecting", [])).toBe(true);
  });

  it("sends everyone to the rebuilt Pipeline, and classic deal links to the deal page", () => {
    expect(hrefFor(pipeline, [])).toBe("/deals");
    expect(preferRebuilt(`/pipeline?deal=${ID}`, [])).toBe(`/deals/${ID}`);
    expect(preferRebuilt(`/pipeline?stage=demo_done&deal=${ID}`, [])).toBe(`/deals/${ID}`);
    expect(preferRebuilt(`/deals/${ID}`, [])).toBe(`/deals/${ID}`);
    expect(preferRebuilt("/pipeline?stalled=1", [])).toBe("/deals?stalled=1");
    expect(isActive(pipeline, `/deals/${ID}`, [])).toBe(true);
    expect(isRebuiltPath(`/deals/${ID}`)).toBe(true);
    expect(isRebuiltPath("/sequences")).toBe(true);
  });

  it("highlights Prospects, not Accounts, on a prospect record", () => {
    expect(isActive(prospects, `/account-sourcing/contacts/${ID}`, [])).toBe(true);
    expect(isActive(accounts, `/account-sourcing/contacts/${ID}`, [])).toBe(false);
    expect(isActive(accounts, `/accounts/${ID}`, ["accounts_v2"])).toBe(true);
  });

  it("opens Tasks from My day: My day carries the due badge and stays lit on Tasks, which search still finds", () => {
    expect(NAV[0].items[0]).toBe(myDay);
    expect(myDay.badge).toBe("due");
    expect(isActive(myDay, "/tasks", [])).toBe(true);
    expect(NAV.flatMap((group) => group.items).some((item) => item.to === "/tasks")).toBe(false);
    expect(MORE_PAGES.map((item) => item.to)).toContain("/tasks");
    expect(isRebuiltPath("/tasks")).toBe(true);
  });

  it("lets only rebuilt pages lay themselves out", () => {
    expect(isRebuiltPath("/accounts/find")).toBe(true);
    expect(isRebuiltPath(`/prospects/${ID}`)).toBe(true);
    expect(isRebuiltPath("/prospecting")).toBe(false);
    expect(isRebuiltPath("/account-sourcing")).toBe(false);
  });
});
