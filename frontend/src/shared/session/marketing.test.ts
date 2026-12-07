import { describe, expect, it } from "vitest";

import { canDeleteAccount, canEditAccount, ownerRights } from "@/features/accounts/access";
import { canAssignProspect, canDeleteProspect, canEditProspect } from "@/features/prospects/access";
import type { MeRead } from "@/shared/api/generated/model";
import { adminHere, isMarketingAccount } from "./marketing";

const me = (over: Partial<MeRead> = {}): MeRead => ({ id: "m1", name: "Maithili", email: "m@beacon.li", role: "marketing", is_admin: false, capabilities: [], flags: [], impersonated_by: null, ...over });
const person = (id: string) => ({ id, name: id });
const account = (over: Partial<{ lead_origin: string | null; shared: boolean; owner: { id: string; name: string } | null; sdr: { id: string; name: string } | null; marketing_sdr: { id: string; name: string } | null }> = {}) => ({
  lead_origin: null,
  shared: false,
  owner: null,
  sdr: null,
  ...over,
});

describe("the marketing role's admin-level rights stay in Marketing Inbound", () => {
  it("acts as an admin inside Marketing Inbound only, and never while viewing as someone", () => {
    expect(adminHere(me(), true)).toBe(true);
    expect(adminHere(me(), false)).toBe(false);
    expect(adminHere(me({ role: "marketing_head" }), true)).toBe(true); // the marketing head works Marketing Inbound the same way
    expect(adminHere(me({ role: "marketing_head" }), false)).toBe(false);
    expect(adminHere(me({ role: "sdr" }), true)).toBe(false);
    expect(adminHere(me({ role: "admin", is_admin: true }), false)).toBe(true);
    expect(adminHere(me({ impersonated_by: "admin-1", view_only: true }), true)).toBe(false);
  });

  it("edits marketing-only and shared accounts, sets their marketing owners, and deletes only marketing-only ones", () => {
    const inbound = account({ lead_origin: "marketing" });
    const shared = account({ shared: true });
    const regular = account();
    expect([inbound, shared, regular].map(isMarketingAccount)).toEqual([true, true, false]);
    expect([inbound, shared, regular].map((a) => canEditAccount(me(), a))).toEqual([true, true, false]);
    expect(ownerRights(me(), inbound)).toEqual({ own: true, marketing: false });
    // A shared account's sourcing pair belongs to Accounts; marketing sets only its marketing pair.
    expect(ownerRights(me(), shared)).toEqual({ own: false, marketing: true });
    expect(ownerRights(me(), regular)).toEqual({ own: false, marketing: false });
    expect([inbound, shared].map((a) => canDeleteAccount(me(), a))).toEqual([true, false]);
  });

  it("lets a shared account's marketing SDR edit it, like its own owners", () => {
    const rep = me({ id: "s1", role: "sdr" });
    expect(canEditAccount(rep, { ...account({ shared: true }), marketing_sdr: person("s1") })).toBe(true);
    expect(canEditAccount(rep, account({ shared: true }))).toBe(false);
    expect(ownerRights(rep, account({ shared: true }))).toEqual({ own: false, marketing: false });
  });

  it("works the prospects with the marketing mark, and no others", () => {
    const lead = { owner: null, sdr: null, lead_origin: "marketing" };
    const sales = { owner: null, sdr: null, lead_origin: null };
    expect([canEditProspect(me(), lead), canAssignProspect(me(), lead), canDeleteProspect(me(), lead)]).toEqual([true, true, true]);
    expect([canEditProspect(me(), sales), canAssignProspect(me(), sales), canDeleteProspect(me(), sales)]).toEqual([false, false, false]);
    expect(canEditProspect(me({ role: "sdr" }), lead)).toBe(false);
  });
});
