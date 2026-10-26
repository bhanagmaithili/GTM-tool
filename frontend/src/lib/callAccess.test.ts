import { describe, expect, it } from "vitest";
import type { User } from "../types";
import { canLogCall } from "./callAccess";
import { canEditRecord } from "./recordAccess";

describe("canLogCall", () => {
  const teammatesProspect = { assigned_to_id: "other", sdr_id: "other" };

  for (const role of ["admin", "superadmin", "ae", "sdr"] as const) {
    it(`${role} can log a call on a teammate's prospect`, () => {
      const user = { id: "me", role } as User;
      expect(canLogCall(user, teammatesProspect)).toBe(true);
    });
  }

  it("marketing only logs calls on prospects it owns", () => {
    const user = { id: "me", role: "marketing" } as User;
    expect(canLogCall(user, teammatesProspect)).toBe(false);
    expect(canLogCall(user, { assigned_to_id: "me" })).toBe(true);
  });

  it("does not widen editing: LinkedIn logging stays owner-only", () => {
    const user = { id: "me", role: "sdr" } as User;
    expect(canEditRecord(user, teammatesProspect)).toBe(false);
  });

  it("needs a signed-in user", () => {
    expect(canLogCall(null, teammatesProspect)).toBe(false);
  });
});
