import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, TeamMember } from "@/shared/api/generated/model";
import type { SaveDeal } from "./useDealPatch";
import { useOwnerSync } from "./useOwnerSync";

const TEAM = [{ id: "pj", name: "Pravalika Jamalpur", role: "ae" }] as TeamMember[];

function Harness({ deal, save }: { deal: Partial<DealDetail>; save: SaveDeal }) {
  const owners = useOwnerSync({ account: { id: "a1", name: "Invoca" }, ...deal } as DealDetail, TEAM, save);
  return (
    <>
      <button type="button" onClick={() => void owners.pick("assigned_to_id", "pj")}>
        Pick Pravalika
      </button>
      {owners.dialog}
    </>
  );
}

describe("useOwnerSync", () => {
  it("asks before a live deal's new AE goes on the account and its other live deals, and Change them all is the default", async () => {
    const save = vi.fn(async () => undefined);
    render(<Harness deal={{ owner_follows_account: true, other_live_deals: 2 }} save={save} />);
    await userEvent.click(screen.getByRole("button", { name: "Pick Pravalika" }));
    expect(screen.getByText("Also change the account and its 2 other live deals?")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Change them all" })).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Only this deal" }));
    expect(save).toHaveBeenCalledWith({ assigned_to_id: "pj", also_account: false });
  });

  it("just saves when there's nothing else to change, the account following on the server", async () => {
    const save = vi.fn(async () => undefined);
    render(<Harness deal={{ owner_follows_account: true, other_live_deals: 0 }} save={save} />);
    await userEvent.click(screen.getByRole("button", { name: "Pick Pravalika" }));
    expect(save).toHaveBeenCalledWith({ assigned_to_id: "pj" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
