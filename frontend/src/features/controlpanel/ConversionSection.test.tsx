import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ConversionBody } from "./ConversionSection";

const page = {
  period_label: "This week",
  funnel: [],
  rule_fields: [],
  rule_values: {},
  unmapped: 1,
  sources: [
    { id: "1", source: "Forms", capture_method: null, reaches_crm: "yes", attribution_key: null, note: null, leads: null, counted_from: null },
    { id: "2", source: "Meetings at events", capture_method: null, reaches_crm: "yes", attribution_key: null, note: null, leads: null, counted_from: "meetings tied to an event on a Tier 1 account" },
  ],
};
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({
  useControlConversion: () => ({ isPending: false, isError: false, data: page }),
}));

describe("the lead sources table", () => {
  it("says a record-counted source is counted from CRM records, and counts only the mappable one as unmapped", () => {
    render(<ConversionBody motionKey="be-found" period="week" editing={false} />);
    expect(screen.getByText("Counted from CRM records")).toBeTruthy();
    expect(screen.getByText("Not counted yet")).toBeTruthy();
    expect(screen.getByText("meetings tied to an event on a Tier 1 account")).toBeTruthy();
    expect(screen.getByText(/1 of 2 sources have no lead field mapped/)).toBeTruthy();
  });
});
