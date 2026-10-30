import { describe, expect, it } from "vitest";

import { homeKind, isAdminRole, isOwner } from "./roles";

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
});
