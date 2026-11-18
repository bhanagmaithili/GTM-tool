import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ResearchNotes } from "./ResearchNotes";

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "comparison_page", can_edit: true, research_notes: null, ...over }) as unknown as ContentPieceDetail;

function show(p: ContentPieceDetail, save = vi.fn()) {
  render(
    <TooltipProvider>
      <ResearchNotes piece={p} busy={false} save={save} />
    </TooltipProvider>,
  );
  return save;
}

describe("Research notes on an article or a comparison page", () => {
  it("shows nothing on any other kind of piece", () => {
    const { container } = render(<ResearchNotes piece={piece({ kind: "post" })} busy={false} save={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("saves what was pasted, trimmed, under the key research_notes", async () => {
    const save = show(piece());
    expect(screen.getByRole("button", { name: "Save research notes" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Research notes" }), "  https://example.com/launch  ");
    await userEvent.click(screen.getByRole("button", { name: "Save research notes" }));
    expect(save).toHaveBeenCalledWith({ research_notes: "https://example.com/launch" });
  });

  it("says what to paste, in the words of the kind", () => {
    show(piece());
    expect(screen.getByText(/about the rival/)).toBeInTheDocument();
  });

  it("works the same on an article and says it is for the article", () => {
    show(piece({ kind: "article" }));
    expect(screen.getByText(/for this article/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Research notes" })).toBeInTheDocument();
  });

  it("is read-only for someone who may not edit, and says so when there are none", () => {
    show(piece({ can_edit: false }));
    expect(screen.getByText("No research notes yet.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("shows the saved notes read-only", () => {
    show(piece({ can_edit: false, research_notes: "https://example.com/a" }));
    expect(screen.getByText("https://example.com/a")).toBeInTheDocument();
  });

  it("lets saved notes be cleared", async () => {
    const save = show(piece({ research_notes: "old" }));
    await userEvent.clear(screen.getByRole("textbox", { name: "Research notes" }));
    await userEvent.click(screen.getByRole("button", { name: "Save research notes" }));
    expect(save).toHaveBeenCalledWith({ research_notes: "" });
  });
});
