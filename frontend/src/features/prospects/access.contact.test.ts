import { describe, expect, it } from "vitest";

import { canEditProspect, canEditProspectContact } from "./access";

const me = (role: string, extra: Record<string, unknown> = {}) => ({ id: "u-1", role, is_admin: role === "admin", capabilities: [], view_only: false, ...extra }) as never;
const someoneElses = { owner: { id: "u-2", name: "Other" }, sdr: null } as never;

describe("who fixes a prospect's phone, email and LinkedIn", () => {
  it("is any rep, not only the prospect's own (Rakesh, 5 Nov), while the rest stays theirs", () => {
    expect(canEditProspectContact(me("sdr"), someoneElses)).toBe(true);
    expect(canEditProspectContact(me("ae"), someoneElses)).toBe(true);
    expect(canEditProspect(me("sdr"), someoneElses)).toBe(false);
  });

  it("isn't someone viewing as a teammate without leave to change things", () => {
    expect(canEditProspectContact(me("sdr", { view_only: true }), someoneElses)).toBe(false);
  });
});
