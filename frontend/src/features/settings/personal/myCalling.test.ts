import { describe, expect, it } from "vitest";

import { callingLine } from "./myCalling";

const base = { aircall_on: true, connected: true, set_up: false, aircall_user: null, aircall_number: null };

describe("the rep's Calling line", () => {
  it("says who and which number once an admin has saved them", () => {
    expect(callingLine({ ...base, set_up: true, aircall_user: "dyuthith@beacon.li", aircall_number: "+44 20 7946 0000" })).toEqual({ ready: true, text: "Aircall: connected as dyuthith@beacon.li, number +44 20 7946 0000. Aircall calls ring in the Aircall phone at the bottom left of the CRM." });
    expect(callingLine({ ...base, set_up: true, aircall_user: "d@beacon.li", aircall_number: "+1" }, true).text).toContain("hidden on this browser");
  });
  it("sends them to an admin while nothing is saved, or Aircall isn't connected or is off", () => {
    expect(callingLine(base).text).toContain("not set up for you. Ask an admin");
    expect(callingLine({ ...base, connected: false }).text).toContain("isn't connected");
    expect(callingLine({ ...base, aircall_on: false }).text).toContain("off for this workspace");
  });
});
