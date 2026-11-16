import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ThemeRequest } from "./ThemeRequest";

const api = vi.hoisted(() => ({ change: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({ useChangeContentSequence: () => ({ mutateAsync: api.change, isPending: false }) }));

describe("ThemeRequest", () => {
  it("saves the new words for someone who can edit, and only once they changed", async () => {
    const onSaved = vi.fn();
    render(<ThemeRequest sequenceId="s1" value="Pick a story" canEdit approved={false} onSaved={onSaved} />);
    expect(screen.queryByRole("button", { name: "Save theme request" })).toBeNull();
    await userEvent.type(screen.getByRole("textbox"), " and the angle");
    await userEvent.click(screen.getByRole("button", { name: "Save theme request" }));
    expect(api.change).toHaveBeenCalledWith({ sequenceId: "s1", data: { theme_request: "Pick a story and the angle" } });
    expect(onSaved).toHaveBeenCalled();
  });

  it("is read-only for everyone else and says the usual wording stays when empty", () => {
    render(<ThemeRequest sequenceId="s1" value={null} canEdit={false} approved onSaved={vi.fn()} />);
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.getByText("The theme task keeps its usual wording.")).toBeTruthy();
  });
});
