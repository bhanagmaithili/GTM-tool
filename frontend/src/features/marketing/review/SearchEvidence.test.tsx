import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { SearchEvidence } from "./SearchEvidence";

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "article", can_edit: true, use_search_evidence: true, ...over }) as unknown as ContentPieceDetail;

describe("Search evidence on a piece", () => {
  it("shows nothing on a kind with no research", () => {
    const { container } = render(<SearchEvidence piece={piece({ kind: "post" })} busy={false} save={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is on by default and turning it off saves use_search_evidence false", async () => {
    const save = vi.fn();
    render(<SearchEvidence piece={piece()} busy={false} save={save} />);
    const box = screen.getByRole("checkbox", { name: "Add search evidence to the research" });
    expect(box).toBeChecked();
    await userEvent.click(box);
    expect(save).toHaveBeenCalledWith({ use_search_evidence: false });
  });

  it("says so, read only, when the author may not edit", () => {
    render(<SearchEvidence piece={piece({ can_edit: false, use_search_evidence: false })} busy={false} save={vi.fn()} />);
    expect(screen.getByText("Search evidence is turned off for this piece.")).toBeInTheDocument();
  });
});
