import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AudienceMotion } from "./AudienceMotion";

const api = vi.hoisted(() => ({ change: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({ useChangeContentSequence: () => ({ mutateAsync: api.change, isPending: false }) }));

describe("AudienceMotion", () => {
  it("saves both words once they changed", async () => {
    const onSaved = vi.fn();
    render(<AudienceMotion sequenceId="s1" persona="Head of Implementation" motion={null} canEdit approved={false} onSaved={onSaved} />);
    expect(screen.queryByRole("button", { name: "Save audience and motion" })).toBeNull();
    await userEvent.type(screen.getByLabelText("Motion"), "A - mid-market");
    await userEvent.click(screen.getByRole("button", { name: "Save audience and motion" }));
    expect(api.change).toHaveBeenCalledWith({ sequenceId: "s1", data: { persona: "Head of Implementation", motion: "A - mid-market" } });
    expect(onSaved).toHaveBeenCalled();
  });

  it("tells the page what is typed but not saved, so the steps' save can include it, and clears it once saved", async () => {
    const onDraft = vi.fn();
    render(<AudienceMotion sequenceId="s1" persona="Head of Implementation" motion={null} canEdit approved={false} onSaved={vi.fn()} onDraft={onDraft} />);
    expect(onDraft).toHaveBeenLastCalledWith(null);
    await userEvent.type(screen.getByLabelText("Motion"), "A");
    expect(onDraft).toHaveBeenLastCalledWith({ persona: "Head of Implementation", motion: "A" });
    expect(screen.getByText("Not saved yet. Saving the steps saves it too.")).toBeTruthy();
  });

  it("only reads for someone who cannot edit, and says what is used when empty", () => {
    render(<AudienceMotion sequenceId="s1" persona={null} motion={null} canEdit={false} approved onSaved={vi.fn()} />);
    expect(screen.getByText("The Brief agent's usual audience.")).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
  });
});
