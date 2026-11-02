import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { SavedViewsMenu } from "./saved-views-menu";

const VIEWS = [
  { id: "a", name: "My champions" },
  { id: "b", name: "Call today" },
];

function setup(props: Partial<Parameters<typeof SavedViewsMenu>[0]> = {}) {
  const handlers = { onApply: vi.fn(), onDelete: vi.fn(), onSave: vi.fn() };
  render(<SavedViewsMenu views={VIEWS} description="Only you see your views." {...handlers} {...props} />);
  return handlers;
}

describe("SavedViewsMenu", () => {
  it("opens a saved view, with its count", async () => {
    const { onApply } = setup({ counts: { a: 1204 } });
    await userEvent.click(screen.getByRole("button", { name: "Your saved views" }));
    expect(screen.getByText("1,204")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("menuitem", { name: /My champions/ }));
    expect(onApply).toHaveBeenCalledWith("a");
  });

  it("names the button after the view you're on", () => {
    setup({ activeId: "b" });
    expect(screen.getByRole("button", { name: "Your saved views" })).toHaveTextContent("Call today");
  });

  it("saves changed filters from right beside the tabs", async () => {
    const { onSave } = setup({ offerSave: true });
    await userEvent.click(screen.getByRole("button", { name: "Save as view" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Name" }), "  Follow-ups  ");
    await userEvent.click(screen.getByRole("button", { name: "Save view" }));
    expect(onSave).toHaveBeenCalledWith("Follow-ups");
  });

  it("deletes without opening the view", async () => {
    const { onApply, onDelete } = setup();
    await userEvent.click(screen.getByRole("button", { name: "Your saved views" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete the view Call today" }));
    expect(onDelete).toHaveBeenCalledWith("b");
    expect(onApply).not.toHaveBeenCalled();
  });

  it("can't save or delete in View as", async () => {
    setup({ readOnly: true, offerSave: true });
    expect(screen.queryByRole("button", { name: "Save as view" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Your saved views" }));
    expect(screen.queryByRole("menuitem", { name: /Save these filters/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Delete the view/ })).not.toBeInTheDocument();
  });
});
