import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PrepNotes } from "./PrepNotes";

const NOW = new Date("2026-10-28T12:00:00Z");

function setup(notes: Parameters<typeof PrepNotes>[0]["notes"], canEdit = true) {
  const save = vi.fn().mockResolvedValue(undefined);
  const remove = vi.fn().mockResolvedValue(undefined);
  const context = vi.fn().mockResolvedValue({ text: "Today is Wednesday. Help me prepare for call number 2." });
  render(
    <TooltipProvider>
      <PrepNotes notes={notes} save={save} remove={remove} context={context} canEdit={canEdit} now={NOW} />
    </TooltipProvider>,
  );
  return { save, remove, context };
}

describe("PrepNotes", () => {
  it("takes pasted notes, and copies our context for the rep's own AI", async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    const { save, context } = setup(null);

    await user.click(screen.getByRole("button", { name: "Use my own notes" }));
    await user.click(screen.getByRole("button", { name: /Copy context for your AI/ }));
    expect(context).toHaveBeenCalledOnce();
    expect(writeText).toHaveBeenCalledWith("Today is Wednesday. Help me prepare for call number 2.");

    expect(screen.getByRole("button", { name: "Save notes" })).toBeDisabled();
    await user.type(screen.getByLabelText("Your prep notes"), "Lead with go-live time");
    await user.click(screen.getByRole("button", { name: "Save notes" }));
    expect(save).toHaveBeenCalledWith("Lead with go-live time");
  });

  it("puts the context in a box to copy by hand when the browser blocks the clipboard", async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("Document is not focused"));
    setup(null);
    await user.click(screen.getByRole("button", { name: "Use my own notes" }));
    await user.click(screen.getByRole("button", { name: /Copy context for your AI/ }));
    expect(await screen.findByLabelText("Context to copy")).toHaveValue("Today is Wednesday. Help me prepare for call number 2.");
  });

  it("shows saved notes with who pasted them, and only an editor can change them", async () => {
    const notes = { text: "## Plan\n- Ask about UAT", by: { id: "u1", name: "Sam SDR" }, at: "2026-10-28T10:00:00Z" };
    const { remove } = setup(notes);
    expect(screen.getByText(/Pasted by Sam SDR/)).toHaveTextContent("not checked");
    expect(screen.getByText("Ask about UAT")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(remove).toHaveBeenCalledOnce();
  });

  it("offers nothing to someone who can't edit when there are no notes", () => {
    const { container } = render(
      <TooltipProvider>
        <PrepNotes notes={null} save={vi.fn()} remove={vi.fn()} context={vi.fn()} canEdit={false} now={NOW} />
      </TooltipProvider>,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
