import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { ProspectListItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountGroups } from "./AccountGroups";

vi.mock("@/shared/api/generated/timeline/timeline", () => ({ useGetCampaignTimelineSummaries: () => ({ data: undefined }) }));
vi.mock("./useRefreshProspects", () => ({ useRefreshProspects: () => vi.fn() }));
vi.mock("./ProspectFlags", () => ({ TopFlag: () => null, BuyingRoleTag: () => null }));
vi.mock("./ReachCell", () => ({ ReachCell: () => null }));
vi.mock("./ProspectReviewActions", () => ({ ProspectReviewActions: () => null }));
vi.mock("@/features/sequences/EnrollDialog", () => ({ EnrollDialog: ({ account }: { account: { name: string } }) => <p>Adding everyone at {account.name}</p> }));

const row = { id: "p1", name: "Pat Lee", title: "VP", account: { id: "a1", name: "Acme" }, calls: 0, last_touch_at: null, call_disposition: null, buying_role: null, campaign: null } as unknown as ProspectListItem;

function show(canEnroll: boolean) {
  render(
    <TooltipProvider>
      <MemoryRouter>
        <AccountGroups rows={[row]} options={undefined} now={new Date("2026-11-01T12:00:00Z")} linkState={{}} canEnroll={canEnroll} />
      </MemoryRouter>
    </TooltipProvider>,
  );
}

describe("By account", () => {
  it("adds everyone at an account from its header", () => {
    show(true);

    fireEvent.click(screen.getByRole("button", { name: "Add everyone" }));

    expect(screen.getByText("Adding everyone at Acme")).toBeInTheDocument();
  });

  it("doesn't offer it to someone who can't add people", () => {
    show(false);

    expect(screen.queryByRole("button", { name: "Add everyone" })).not.toBeInTheDocument();
  });
});
