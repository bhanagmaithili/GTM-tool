import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentSequenceDetail, TeamMember } from "@/shared/api/generated/model";
import { Approvers } from "./Approvers";

const api = vi.hoisted(() => ({ change: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({ useChangeContentSequence: () => ({ mutateAsync: api.change, isPending: false }) }));

const TEAM = [
  { id: "u1", name: "Raghav" },
  { id: "u2", name: "Rakesh" },
] as TeamMember[];
const SEQ = { id: "s1", status: "draft", approver: { id: "u1", name: "Raghav" }, approver_role: null, second_approver: null, second_approver_role: null, approval_stage: 0, can_edit: true } as unknown as ContentSequenceDetail;

describe("Approvers", () => {
  it("adds a second approver, and a role is sent as a role", async () => {
    const onSaved = vi.fn();
    render(<Approvers sequence={SEQ} team={TEAM} onSaved={onSaved} />);
    expect(screen.queryByRole("button", { name: "Save approvers" })).toBeNull();
    const [, second] = screen.getAllByRole("combobox");
    await userEvent.selectOptions(second, "u2");
    await userEvent.click(screen.getByRole("button", { name: "Save approvers" }));
    expect(api.change).toHaveBeenCalledWith({ sequenceId: "s1", data: { approver_id: "u1", approver_role: null, second_approver_id: "u2", second_approver_role: null } });
    await userEvent.selectOptions(second, "role:product");
    await userEvent.click(screen.getByRole("button", { name: "Save approvers" }));
    expect(api.change).toHaveBeenLastCalledWith({ sequenceId: "s1", data: { approver_id: "u1", approver_role: null, second_approver_id: null, second_approver_role: "product" } });
    expect(onSaved).toHaveBeenCalled();
  });

  it("is read-only for everyone else and says who is next", () => {
    const seq = { ...SEQ, can_edit: false, second_approver: { id: "u2", name: "Rakesh" } } as unknown as ContentSequenceDetail;
    render(<Approvers sequence={seq} team={TEAM} onSaved={vi.fn()} />);
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText("Approver Raghav")).toBeTruthy();
    expect(screen.getByText("Then Rakesh")).toBeTruthy();
  });
});
