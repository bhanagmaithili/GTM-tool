import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { PieceFields } from "./PieceFields";
import { isNewFlowPiece, onNewFlow } from "./newFlowFlag";

vi.mock("./PieceAttachments", () => ({ PieceAttachments: () => null })); // the attachments have their own test
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Priya" }, { id: "u2", name: "Raghav" }] }) }));

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "article", can_edit: true, new_flow: true, rich_editor: true, required_missing: [], byline: null, cta_text: null, cta_route: null, editor: null, ...over }) as unknown as ContentPieceDetail;

describe("the new-flow flag is the server's answer for the piece's channel", () => {
  it("is off unless the piece says its channel is on the new flow", () => {
    expect(onNewFlow({})).toBe(false);
    expect(onNewFlow({ new_flow: false })).toBe(false);
    expect(onNewFlow({ new_flow: true })).toBe(true);
    expect(isNewFlowPiece({ new_flow: false, rich_editor: true })).toBe(false);
    expect(isNewFlowPiece({ new_flow: true, rich_editor: true })).toBe(true);
    expect(isNewFlowPiece({ new_flow: true, rich_editor: false })).toBe(false); // the channel or piece chose plain text
  });
});

describe("PieceFields", () => {
  it("renders nothing for a piece on an ordinary channel", () => {
    const { container } = render(<PieceFields piece={piece({ new_flow: false })} busy={false} save={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says what is still needed before review, in the server's words", () => {
    render(<PieceFields piece={piece({ required_missing: [{ field: "slug", reason: "Add the page address (slug) (Publish details)." }, { field: "cta", reason: "Add a call to action (Call to action box)." }] })} busy={false} save={vi.fn()} />);
    const box = screen.getByRole("status", { name: "Still needed before review" });
    expect(box).toHaveTextContent("Add the page address (slug)");
    expect(box).toHaveTextContent("Add a call to action");
  });

  it("saves the call to action when a box is left, and only when it changed", () => {
    const save = vi.fn();
    render(<PieceFields piece={piece({ cta_text: "Book a demo" })} busy={false} save={save} />);
    const words = screen.getByLabelText("Call to action words");
    fireEvent.blur(words);
    expect(save).not.toHaveBeenCalled();
    fireEvent.change(words, { target: { value: " Read the guide " } });
    fireEvent.blur(words);
    expect(save).toHaveBeenCalledWith({ cta_text: "Read the guide" });
    const link = screen.getByLabelText("Call to action link");
    fireEvent.change(link, { target: { value: "demo_request" } });
    fireEvent.blur(link);
    expect(save).toHaveBeenLastCalledWith({ cta_route: "demo_request" });
  });

  it("saves the byline and the editor choice, and an empty one clears it", () => {
    const save = vi.fn();
    render(<PieceFields piece={piece({ byline: { id: "u1", name: "Priya" }, editor: "plain" })} busy={false} save={save} />);
    fireEvent.change(screen.getByLabelText("Byline"), { target: { value: "u2" } });
    expect(save).toHaveBeenLastCalledWith({ byline_id: "u2" });
    fireEvent.change(screen.getByLabelText("Byline"), { target: { value: "" } });
    expect(save).toHaveBeenLastCalledWith({ byline_id: null });
    fireEvent.change(screen.getByLabelText("Editor"), { target: { value: "rich" } });
    expect(save).toHaveBeenLastCalledWith({ editor: "rich" });
    fireEvent.change(screen.getByLabelText("Editor"), { target: { value: "" } });
    expect(save).toHaveBeenLastCalledWith({ editor: null });
  });

  it("is read only for someone who cannot edit, and a founder post keeps its own byline box", () => {
    render(<PieceFields piece={piece({ can_edit: false, kind: "founder_post" })} busy={false} save={vi.fn()} />);
    expect(screen.getByLabelText("Call to action words")).toBeDisabled();
    expect(screen.queryByLabelText("Byline")).not.toBeInTheDocument();
  });
});
