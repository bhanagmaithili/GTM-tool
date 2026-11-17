import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { PlanChannelRow } from "@/shared/api/generated/model";
import { ChannelsTable } from "./ChannelsSection";

const row = (over: Record<string, unknown>) => ({ id: "c1", name: "Pillar pages", motion_key: "be-found", motion_name: "Be found", group: "running", counts: {}, approver: null, approver_note: null, ...over }) as unknown as PlanChannelRow;
const show = (rows: PlanChannelRow[]) => render(<MemoryRouter><ChannelsTable rows={rows} group="all" period="30 days" /></MemoryRouter>);

describe("the Approver column", () => {
  it("says under its header that the chain shows where the channel has a content sequence, otherwise the channel's approver", () => {
    show([row({ approver: { name: "Raghav Kumar" } })]);
    expect(screen.getByText("Shows the approval chain where the channel has a content sequence; otherwise the channel's approver.")).toBeTruthy();
    expect(screen.getByText("Raghav Kumar")).toBeTruthy();
  });

  it("shows the whole chain instead of the single name when the channel has one", () => {
    show([row({ approver: { name: "Raghav Kumar" }, approval_chains: [{ kind: "page", kind_label: "Page", steps: [{ label: "Review", who: "Harika", role_label: null, nobody: false, optional: false, stage: 1 }, { label: "Approve", who: "Raghav", role_label: null, nobody: false, optional: false, stage: 1 }] }] })]);
    expect(document.body.textContent).toContain("Harika, then Raghav");
    expect(screen.queryByText("Raghav Kumar")).toBeNull();
  });
});
