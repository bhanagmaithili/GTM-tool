import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PartnerBulkBar } from "./PartnerBulkBar";

const enroll = vi.hoisted(() => ({ props: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn(async () => undefined) }) }));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({ useBulkChangePartnerAccounts: () => ({ mutate: vi.fn(), isPending: false }), getListPartnerAccountsQueryKey: () => ["list"] }));
vi.mock("@/features/accounts/AccountsEnrollDialog", () => ({
  AccountsEnrollDialog: (props: { accountIds: string[]; onlyFree: boolean; onDone: () => void }) => {
    enroll.props(props);
    return <button onClick={props.onDone}>enroll dialog for {props.accountIds.join(",")}</button>;
  },
}));

describe("Add to sequence on the partner accounts list", () => {
  it("opens the same enrol dialog as Sales' accounts for the ticked accounts, leaving out people already in a sequence, and clears the ticks when done", () => {
    const onClear = vi.fn();
    render(<PartnerBulkBar ids={["a", "b"]} team={[]} onClear={onClear} />);
    expect(screen.queryByText(/enroll dialog/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Add to sequence/ }));
    expect(enroll.props).toHaveBeenCalledWith(expect.objectContaining({ accountIds: ["a", "b"], onlyFree: true }));
    fireEvent.click(screen.getByText("enroll dialog for a,b"));
    expect(onClear).toHaveBeenCalled();
  });
});
