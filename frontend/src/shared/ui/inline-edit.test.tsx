import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { InlineEdit } from "./inline-edit";

describe("InlineEdit", () => {
  it("saves once when Enter is followed by the blur it causes", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<InlineEdit label="Vertical" value={null} onSave={onSave} />);

    await userEvent.click(screen.getByRole("button", { name: "Edit Vertical" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Vertical" }), "HR Tech{Enter}");
    await userEvent.tab();

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave).toHaveBeenCalledWith("HR Tech");
  });

  it("cancels on Escape and saves nothing when the value is unchanged", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<InlineEdit label="Region" value="EMEA" onSave={onSave} />);

    await userEvent.click(screen.getByRole("button", { name: "Edit Region" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Region" }), " changed{Escape}");
    expect(screen.getByRole("button", { name: "Edit Region" })).toHaveTextContent("EMEA");

    await userEvent.click(screen.getByRole("button", { name: "Edit Region" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Region" }), "{Enter}");
    expect(onSave).not.toHaveBeenCalled();
  });

  it("keeps the editor open with the typed text when saving fails", async () => {
    const onSave = vi.fn().mockRejectedValue(new Error("conflict"));
    render(<InlineEdit label="Funding" value={null} onSave={onSave} />);

    await userEvent.click(screen.getByRole("button", { name: "Edit Funding" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Funding" }), "Series B{Enter}");

    expect(screen.getByRole("textbox", { name: "Funding" })).toHaveValue("Series B");
  });

  it("shows read-only values without an editor", () => {
    render(<InlineEdit label="Industry" value="SaaS" readOnly onSave={vi.fn()} />);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText("SaaS")).toBeInTheDocument();
  });
});
