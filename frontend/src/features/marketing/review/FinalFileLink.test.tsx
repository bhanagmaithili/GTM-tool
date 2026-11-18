import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { FinalFileLink } from "./FinalFileLink";

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "video", stage: 2, can_edit: true, link: null, ...over }) as unknown as ContentPieceDetail;

function show(p: ContentPieceDetail, save = vi.fn()) {
  render(
    <TooltipProvider>
      <FinalFileLink piece={p} busy={false} save={save} />
    </TooltipProvider>,
  );
  return save;
}

describe("Final file link on a video piece", () => {
  it("shows only for a video in stage 2", () => {
    for (const over of [{ kind: "post" }, { stage: 1 }, { stage: null }]) {
      const { container, unmount } = render(<FinalFileLink piece={piece(over)} busy={false} save={vi.fn()} />);
      expect(container).toBeEmptyDOMElement();
      unmount();
    }
    show(piece());
    expect(screen.getByRole("textbox", { name: "Final file link" })).toBeInTheDocument();
  });

  it("saves the trimmed https address under the key link", async () => {
    const save = show(piece());
    expect(screen.getByRole("button", { name: "Save link" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Final file link" }), "  https://files.example.com/final.mp4 ");
    await userEvent.click(screen.getByRole("button", { name: "Save link" }));
    expect(save).toHaveBeenCalledWith({ link: "https://files.example.com/final.mp4" });
  });

  it("explains in plain words and will not save an address that is not https", async () => {
    const save = show(piece());
    await userEvent.type(screen.getByRole("textbox", { name: "Final file link" }), "http://example.com/x");
    expect(screen.getByRole("alert")).toHaveTextContent("has to be a web address that starts with https://");
    expect(screen.getByRole("button", { name: "Save link" })).toBeDisabled();
    expect(save).not.toHaveBeenCalled();
  });

  it("lets a saved link be cleared", async () => {
    const save = show(piece({ link: "https://files.example.com/final.mp4" }));
    await userEvent.clear(screen.getByRole("textbox", { name: "Final file link" }));
    await userEvent.click(screen.getByRole("button", { name: "Save link" }));
    expect(save).toHaveBeenCalledWith({ link: null });
  });

  it("is read-only for someone who may not edit: the link when there is one, a plain line when not", () => {
    const { unmount } = render(<FinalFileLink piece={piece({ can_edit: false, link: "https://files.example.com/final.mp4" })} busy={false} save={vi.fn()} />);
    expect(screen.getByRole("link", { name: "https://files.example.com/final.mp4" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
    unmount();
    show(piece({ can_edit: false }));
    expect(screen.getByText("No final file link yet.")).toBeInTheDocument();
  });
});
