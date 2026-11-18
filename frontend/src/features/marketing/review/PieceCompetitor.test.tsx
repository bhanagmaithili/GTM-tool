import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PieceCompetitor } from "./PieceCompetitor";

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "comparison_page", can_edit: true, competitor: null, ...over }) as unknown as ContentPieceDetail;

function show(p: ContentPieceDetail, save = vi.fn()) {
  render(
    <TooltipProvider>
      <PieceCompetitor piece={p} busy={false} save={save} />
    </TooltipProvider>,
  );
  return save;
}

describe("Competitor on a comparison page", () => {
  it("shows nothing on any other kind of piece", () => {
    const { container } = render(<PieceCompetitor piece={piece({ kind: "post" })} busy={false} save={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("tells the author to name one company, not a category", () => {
    show(piece());
    expect(screen.getByText(/Name one company \(for example Rocketlane\), not a category/)).toBeInTheDocument();
  });

  it("saves the name typed, trimmed, under the key competitor", async () => {
    const save = show(piece());
    expect(screen.getByRole("button", { name: "Save competitor" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Competitor" }), "  Acme Corp ");
    await userEvent.click(screen.getByRole("button", { name: "Save competitor" }));
    expect(save).toHaveBeenCalledWith({ competitor: "Acme Corp" });
  });

  it("is read-only for someone who may not edit, and says so when none is named", () => {
    show(piece({ can_edit: false }));
    expect(screen.getByText("No competitor named yet.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("shows the saved name and lets it be cleared", async () => {
    const save = show(piece({ competitor: "Acme" }));
    const box = screen.getByRole("textbox", { name: "Competitor" });
    expect(box).toHaveValue("Acme");
    await userEvent.clear(box);
    await userEvent.click(screen.getByRole("button", { name: "Save competitor" }));
    expect(save).toHaveBeenCalledWith({ competitor: "" });
  });
});
