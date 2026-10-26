import { describe, expect, it } from "vitest";
import { humanizeEnum } from "./labels";

describe("humanizeEnum", () => {
  it.each([
    ["c_level", "C-level"],
    ["not_interested", "Not interested"],
    ["meeting_booked", "Meeting booked"],
    ["do_not_contact_dnc", "Do not contact DNC"],
    ["vp", "VP"],
    ["sdr_handoff", "SDR handoff"],
    ["icp-hot", "ICP hot"],
  ])("%s → %s", (value, expected) => {
    expect(humanizeEnum(value)).toBe(expected);
  });

  it("leaves display text alone", () => {
    expect(humanizeEnum("Demo Scheduled")).toBe("Demo Scheduled");
  });

  it.each([null, undefined, "", "  "])("returns an empty string for %j", (value) => {
    expect(humanizeEnum(value)).toBe("");
  });
});
