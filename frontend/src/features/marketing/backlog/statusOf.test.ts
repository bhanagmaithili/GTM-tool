import { describe, expect, it } from "vitest";

import { statusOf } from "./backlog";

describe("statusOf", () => {
  it("knows the listed statuses", () => {
    expect(statusOf("accepted")).toEqual({ label: "Accepted", color: "green" });
  });
  it("shows a new status as given, in grey, and never throws", () => {
    expect(statusOf("snoozed")).toEqual({ label: "snoozed", color: "gray" });
    expect(statusOf("")).toEqual({ label: "Unknown", color: "gray" });
  });
});
