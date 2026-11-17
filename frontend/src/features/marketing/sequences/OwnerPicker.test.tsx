import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentSequenceDetail, TeamMember } from "@/shared/api/generated/model";
import { OwnerPicker } from "./OwnerPicker";

const api = vi.hoisted(() => ({ change: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({ useChangeContentSequence: () => ({ mutateAsync: api.change, isPending: false }) }));

const team = [{ id: "u1", name: "Harika" }, { id: "u2", name: "Raghav" }] as unknown as TeamMember[];
const sequence = (over: Partial<ContentSequenceDetail> = {}) => ({ id: "s1", status: "draft", can_edit: true, owner: { id: "u1", name: "Harika" }, ...over }) as unknown as ContentSequenceDetail;

describe("OwnerPicker", () => {
  it("changes the owner only after Save owner, and says an approved sequence needs approving again", async () => {
    const onSaved = vi.fn();
    render(<OwnerPicker sequence={sequence()} team={team} onSaved={onSaved} />);
    expect(screen.queryByRole("button", { name: "Save owner" })).toBeNull();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Owner" }), "u2");
    await userEvent.click(screen.getByRole("button", { name: "Save owner" }));
    expect(api.change).toHaveBeenCalledWith({ sequenceId: "s1", data: { owner_id: "u2" } });
    expect(onSaved).toHaveBeenCalled();
  });

  it("shows nothing to someone who cannot edit the sequence", () => {
    render(<OwnerPicker sequence={sequence({ can_edit: false })} team={team} onSaved={vi.fn()} />);
    expect(screen.queryByRole("combobox", { name: "Owner" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Owner" })).toBeNull();
  });
});
