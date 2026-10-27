import { describe, expect, it } from "vitest";

import { NAV, hrefFor, isActive, isRebuiltPath, preferRebuilt } from "./nav";

const accounts = NAV.flatMap((group) => group.items).find((item) => item.label === "Accounts")!;
const prospects = NAV.flatMap((group) => group.items).find((item) => item.label === "Prospects")!;
const pipeline = NAV.flatMap((group) => group.items).find((item) => item.label === "Pipeline")!;
const ID = "7942d8bb-e078-4490-87dd-a3c2c8438b2e";

describe("shell navigation", () => {
  it("sends Accounts to the rebuilt page only for users on its pilot", () => {
    expect(hrefFor(accounts, [])).toBe("/account-sourcing");
    expect(hrefFor(accounts, ["accounts_v2"])).toBe("/accounts");
  });

  it("opens search results for accounts in the rebuilt record when on the pilot", () => {
    expect(preferRebuilt(`/account-sourcing/${ID}`, ["accounts_v2"])).toBe(`/accounts/${ID}`);
    expect(preferRebuilt(`/account-sourcing/${ID}`, [])).toBe(`/account-sourcing/${ID}`);
    expect(preferRebuilt(`/account-sourcing/contacts/${ID}`, ["accounts_v2"])).toBe(`/account-sourcing/contacts/${ID}`);
  });

  it("sends Prospects and prospect links to the rebuilt pages only on their pilot", () => {
    expect(hrefFor(prospects, [])).toBe("/prospecting");
    expect(hrefFor(prospects, ["prospects_v2"])).toBe("/prospects");
    expect(preferRebuilt(`/contacts/${ID}`, ["prospects_v2"])).toBe(`/prospects/${ID}`);
    expect(preferRebuilt(`/account-sourcing/contacts/${ID}`, ["prospects_v2", "accounts_v2"])).toBe(`/prospects/${ID}`);
    expect(preferRebuilt(`/contacts/${ID}`, ["accounts_v2"])).toBe(`/contacts/${ID}`);
    expect(isActive(prospects, `/prospects/${ID}`, ["prospects_v2"])).toBe(true);
  });

  it("sends Pipeline and deal links to the rebuilt pages only on their pilot", () => {
    expect(hrefFor(pipeline, [])).toBe("/pipeline");
    expect(hrefFor(pipeline, ["deals_v2"])).toBe("/deals");
    expect(preferRebuilt(`/pipeline?deal=${ID}`, ["deals_v2"])).toBe(`/deals/${ID}`);
    expect(preferRebuilt(`/pipeline?stage=demo_done&deal=${ID}`, ["deals_v2"])).toBe(`/deals/${ID}`);
    expect(preferRebuilt(`/deals/${ID}`, ["deals_v2"])).toBe(`/deals/${ID}`);
    expect(preferRebuilt("/pipeline?stalled=1", ["deals_v2"])).toBe("/deals?stalled=1");
    expect(preferRebuilt(`/pipeline?deal=${ID}`, [])).toBe(`/pipeline?deal=${ID}`);
    expect(isActive(pipeline, `/deals/${ID}`, ["deals_v2"])).toBe(true);
    expect(isRebuiltPath(`/deals/${ID}`)).toBe(true);
  });

  it("highlights Prospects, not Accounts, on a prospect record", () => {
    expect(isActive(prospects, `/account-sourcing/contacts/${ID}`, [])).toBe(true);
    expect(isActive(accounts, `/account-sourcing/contacts/${ID}`, [])).toBe(false);
    expect(isActive(accounts, `/accounts/${ID}`, ["accounts_v2"])).toBe(true);
  });

  it("lets only rebuilt pages lay themselves out", () => {
    expect(isRebuiltPath("/accounts/find")).toBe(true);
    expect(isRebuiltPath(`/prospects/${ID}`)).toBe(true);
    expect(isRebuiltPath("/prospecting")).toBe(false);
    expect(isRebuiltPath("/account-sourcing")).toBe(false);
  });
});
