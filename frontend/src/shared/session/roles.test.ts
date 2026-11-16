import { describe, expect, it } from "vitest";

import { APPROVALS_CAPABILITIES, homeKind, isAdminRole, isFinanceRole, isOwner, roleLabel } from "./roles";

describe("roles", () => {
  it("gives each leader their own home and reps their day", () => {
    expect(homeKind("ceo")).toBe("company");
    expect(homeKind("superadmin")).toBe("company");
    expect(homeKind("sales_head")).toBe("sales_head");
    expect(homeKind("marketing_head")).toBe("marketing_head");
    expect(homeKind("admin")).toBe("team");
    expect(homeKind("sdr")).toBe("rep");
    expect(homeKind(undefined)).toBe("rep");
  });

  it("treats the CEO as an owner and the Head of Sales as an admin, not the Head of Marketing", () => {
    expect(isOwner("ceo") && isAdminRole("ceo") && isAdminRole("sales_head")).toBe(true);
    expect(isOwner("sales_head") || isAdminRole("marketing_head")).toBe(false);
  });

  it("knows Finance: labelled, not an admin or an owner, and offered the Approvals page by its own capability", () => {
    expect(roleLabel("finance")).toBe("Finance");
    expect(isFinanceRole("finance")).toBe(true);
    expect(isFinanceRole("admin") || isFinanceRole(undefined)).toBe(false);
    expect(isAdminRole("finance") || isOwner("finance")).toBe(false);
    expect(homeKind("finance")).toBe("rep");
    expect(APPROVALS_CAPABILITIES).toEqual(["view_event_finance", "manage_events", "manage_sourcing"]);
  });
});
