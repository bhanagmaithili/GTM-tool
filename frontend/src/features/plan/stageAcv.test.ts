import { describe, expect, it } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import { acvRecorder, checkAcv, startingAcv } from "./stageAcv";

const me = (over: Partial<MeRead> = {}): MeRead => ({ id: "ae1", name: "Pravalika", email: "p@beacon.li", role: "ae", is_admin: false, capabilities: [], flags: [], impersonated_by: null, ...over });
const deal = (over: Partial<{ value: number | null; first_year_acv: number | null; owner: { id: string; name: string } | null }> = {}) => ({
  value: 300000,
  first_year_acv: null,
  owner: { id: "ae1", name: "Pravalika" },
  ...over,
});

describe("first-year ACV on a stage move", () => {
  it("starts from the recorded ACV, else the deal's value", () => {
    expect(startingAcv(deal())).toEqual({ acv: "300000", value: "" });
    expect(startingAcv(deal({ first_year_acv: 120000 }))).toEqual({ acv: "120000", value: "" });
    expect(startingAcv(deal({ value: null }))).toEqual({ acv: "", value: "" });
  });

  it("lets the deal's AE record it, never above the deal's value", () => {
    const recorder = acvRecorder(me(), deal());
    expect(recorder).toEqual({ allowed: true, manager: false });
    expect(checkAcv(deal(), recorder, { acv: "120000", value: "" })).toMatchObject({ ready: true, write: { value: null, firstYearAcv: 120000 } });
    expect(checkAcv(deal(), recorder, { acv: "900000", value: "" })).toMatchObject({ ready: false, error: "It can't be more than the deal's value." });
    expect(checkAcv(deal(), recorder, { acv: "", value: "" }).ready).toBe(false);
  });

  it("asks for the value too when the deal has none", () => {
    const check = checkAcv(deal({ value: null }), acvRecorder(me(), deal()), { acv: "100000", value: "250000" });
    expect(check).toMatchObject({ needsValue: true, ready: true, write: { value: 250000, firstYearAcv: 100000 } });
    expect(checkAcv(deal({ value: null }), acvRecorder(me(), deal()), { acv: "100000", value: "" }).ready).toBe(false);
  });

  it("leaves it to the AE or the Head of Sales when someone else moves the deal", () => {
    const sdr = acvRecorder(me({ id: "sdr1", role: "sdr" }), deal());
    expect(checkAcv(deal(), sdr, startingAcv(deal()))).toMatchObject({ ready: false, editable: false });
    expect(checkAcv(deal(), sdr, startingAcv(deal())).blocked).toContain("Head of Sales");
    expect(checkAcv(deal({ first_year_acv: 120000 }), sdr, startingAcv(deal())).ready).toBe(true);
    expect(acvRecorder(me({ id: "head", capabilities: ["manage_plan"] }), deal())).toEqual({ allowed: true, manager: true });
    expect(acvRecorder(me({ impersonated_by: "admin1", view_only: true }), deal()).allowed).toBe(false);
  });
});
