import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ChainEditor } from "./ChainEditor";
import { ChainProgress } from "./ChainProgress";

const person = { id: "u1", name: "Harika" };

describe("ChainProgress", () => {
  it("shows nothing for a single approval", () => {
    const { container } = render(<ChainProgress steps={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows each step with who it is for and which one is current", () => {
    render(<ChainProgress steps={[{ label: "Product check", approver: person, role: null, state: "done" }, { label: "Final approval", approver: null, role: "account_owner", state: "current" }]} />);
    const steps = within(screen.getByRole("region", { name: "Approval steps" })).getAllByRole("listitem");
    expect(steps[0]).toHaveTextContent("DoneProduct checkHarika");
    expect(steps[1]).toHaveTextContent("NowFinal approvalto be decided");
  });

  it("says the first Approve is not final: a visible two-step state naming what is still needed", () => {
    render(<ChainProgress steps={[{ label: "Writer check", approver: person, role: null, state: "done" }, { label: "Head approval", approver: { id: "u2", name: "Raghav" }, role: null, state: "current" }]} />);
    expect(screen.getByRole("status")).toHaveTextContent("Writer check approved, final approval needed.");
    expect(screen.getByRole("status")).toHaveTextContent("Next: Head approval (Raghav)");
  });

  it("says nothing extra before the first approval or after the last", () => {
    const { rerender } = render(<ChainProgress steps={[{ label: "Writer check", approver: person, role: null, state: "current" }, { label: "Head approval", approver: null, role: null, state: "waiting" }]} />);
    expect(screen.queryByRole("status")).toBeNull();
    rerender(<ChainProgress steps={[{ label: "Writer check", approver: person, role: null, state: "done" }, { label: "Head approval", approver: null, role: null, state: "done" }]} />);
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("ChainEditor", () => {
  const team = [{ id: "u1", name: "Harika" }, { id: "u2", name: "Raghav" }] as never;

  it("saves the steps in order, a person or the account owner, and clears a kind when no steps are left", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    const onHolder = vi.fn().mockResolvedValue(undefined);
    render(<ChainEditor chains={{ post: [{ label: "Check", approver: person, role: null, optional: false }] }} holders={{}} team={team} busy={false} onSave={onSave} onHolder={onHolder} />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Kind of piece"), "page");
    expect(screen.queryByLabelText("Step 1 name")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add a step" }));
    await user.type(screen.getByLabelText("Step 1 name"), "Account owner");
    await user.selectOptions(screen.getByLabelText("Step 1 approver"), "The account owner");
    await user.click(screen.getByRole("button", { name: "Add a step" }));
    await user.type(screen.getByLabelText("Step 2 name"), "Final");
    await user.selectOptions(screen.getByLabelText("Step 2 approver"), "Raghav");
    await user.click(screen.getByRole("button", { name: "Save steps" }));
    expect(onSave).toHaveBeenCalledWith("page", [
      { label: "Account owner", approver_id: null, role: "account_owner", optional: false },
      { label: "Final", approver_id: "u2", role: null, optional: false },
    ]);
    await user.selectOptions(screen.getByLabelText("Kind of piece"), "post");
    await user.click(screen.getByRole("button", { name: "Remove step 1" }));
    await user.click(screen.getByRole("button", { name: "Save steps" }));
    expect(onSave).toHaveBeenLastCalledWith("post", null);
  });

  it("saves an optional role step and names who holds a role", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    const onHolder = vi.fn().mockResolvedValue(undefined);
    render(<ChainEditor chains={{}} holders={{}} team={team} busy={false} onSave={onSave} onHolder={onHolder} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Add a step" }));
    await user.type(screen.getByLabelText("Step 1 name"), "Answerer");
    await user.selectOptions(screen.getByLabelText("Step 1 approver"), "The named answerer");
    await user.click(screen.getByLabelText("Optional"));
    await user.click(screen.getByRole("button", { name: "Save steps" }));
    expect(onSave).toHaveBeenCalledWith("post", [{ label: "Answerer", approver_id: null, role: "named_answerer", optional: true }]);
    await user.selectOptions(screen.getByLabelText("Person for The product reviewer"), "Harika");
    expect(onHolder).toHaveBeenCalledWith("product", "u1");
  });

  it("will not save a step with no name or no approver", async () => {
    render(<ChainEditor chains={{}} holders={{}} team={team} busy={false} onSave={vi.fn()} onHolder={vi.fn()} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Add a step" }));
    expect(screen.getByRole("button", { name: "Save steps" })).toBeDisabled();
  });
});

describe("ChainEditor video stages", () => {
  const team = [{ id: "u2", name: "Raghav" }] as never;

  it("offers a stage for each step of a video only, and saves it", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<ChainEditor chains={{}} holders={{}} team={team} busy={false} onSave={onSave} onHolder={vi.fn()} />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Kind of piece"), "page");
    await user.click(screen.getByRole("button", { name: "Add a step" }));
    expect(screen.queryByLabelText("Step 1 stage")).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Kind of piece"), "video");
    await user.click(screen.getByRole("button", { name: "Add a step" }));
    await user.type(screen.getByLabelText("Step 1 name"), "File approval");
    await user.selectOptions(screen.getByLabelText("Step 1 approver"), "Raghav");
    await user.selectOptions(screen.getByLabelText("Step 1 stage"), "Final file (stage 2)");
    await user.click(screen.getByRole("button", { name: "Save steps" }));
    expect(onSave).toHaveBeenCalledWith("video", [{ label: "File approval", approver_id: "u2", role: null, optional: false, stage: 2 }]);
  });
});

