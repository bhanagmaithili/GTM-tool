import { describe, expect, it } from "vitest";

import { claims, isExpired, needsRenewal } from "./session";

const token = (payload: object) => `x.${btoa(JSON.stringify(payload)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_")}.sig`;

describe("the extension's session", () => {
  const now = 1_800_000_000;
  it("reads who a token is for, and whether it is a view-as one", () => {
    expect(claims(token({ sub: "u1", exp: now + 60 }))).toEqual({ sub: "u1", exp: now + 60 });
    expect(claims(token({ sub: "u1", exp: now, imp_by: "admin" }))?.imp_by).toBe("admin");
    expect(claims("not-a-token")).toBeNull();
    expect(claims(token({ exp: now }))).toBeNull();
  });

  it("renews with six hours left, and drops a token past its time", () => {
    expect(needsRenewal(token({ sub: "u1", exp: now + 7 * 3600 }), now)).toBe(false);
    expect(needsRenewal(token({ sub: "u1", exp: now + 5 * 3600 }), now)).toBe(true);
    expect(isExpired(token({ sub: "u1", exp: now - 1 }), now)).toBe(true);
  });
});
