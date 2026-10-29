import { describe, expect, it } from "vitest";

import { featureOf } from "./featureUse";

describe("featureOf", () => {
  it("tells a record's page from its list", () => {
    expect(featureOf("/accounts")).toBe("accounts");
    expect(featureOf("/accounts/find")).toBe("accounts");
    expect(featureOf("/accounts/3f2a")).toBe("account_page");
    expect(featureOf("/deals/9b1c")).toBe("deal_page");
    expect(featureOf("/meetings/manage")).toBe("meetings");
    expect(featureOf("/meetings/77aa")).toBe("meeting_page");
    expect(featureOf("/sales-analytics/funnel")).toBe("analytics");
    expect(featureOf("/settings/ai")).toBe("settings");
  });

  it("leaves redirects and other pages uncounted", () => {
    expect(featureOf("/pipeline")).toBeNull();
    expect(featureOf("/companies/1")).toBeNull();
    expect(featureOf("/dial")).toBeNull();
  });
});
