import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DealLadderCard } from "./DealLadderCard";

const api = vi.hoisted(() => ({ data: null as unknown, save: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  useGetDealCycleSettings: () => ({ data: api.data }),
  getGetDealCycleSettingsQueryKey: () => ["settings"],
  saveDealCycleSettings: api.save,
}));

describe("Deal cycle reminders", () => {
  beforeEach(() => {
    api.data = { can_edit: true, ladder: [1, 3, 5, 7, 10], john_email: "john@beacon.li", rakesh_email: "rakesh@beacon.li", pricing_approvers: ["john@beacon.li", "rakesh@beacon.li"], document_editors: ["john@beacon.li", "annie@beacon.li"] };
    api.save.mockReset().mockResolvedValue(api.data);
  });

  it("keeps pricing approvers in order and saves who can edit deal folders", async () => {
    render(<DealLadderCard editable />);
    expect(screen.getByLabelText("Who approves pricing, in order")).toHaveValue("john@beacon.li, rakesh@beacon.li");
    fireEvent.change(screen.getByLabelText("Who can edit deal folders"), { target: { value: "john@beacon.li, annie@beacon.li, kim@beacon.li" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith(expect.objectContaining({ pricing_approvers: ["john@beacon.li", "rakesh@beacon.li"], document_editors: ["john@beacon.li", "annie@beacon.li", "kim@beacon.li"] })));
  });
});
