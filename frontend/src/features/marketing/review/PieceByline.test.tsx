import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PieceByline } from "./PieceByline";

vi.mock("@/shared/api/generated/team/team", () => ({
  useListTeamMembers: () => ({
    data: [
      { id: "u1", name: "Rakesh" },
      { id: "u2", name: "Co-founder" },
    ],
  }),
}));

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "founder_post", can_edit: true, byline: null, ...over }) as unknown as ContentPieceDetail;

function show(p: ContentPieceDetail, save = vi.fn(), busy = false) {
  render(
    <TooltipProvider>
      <PieceByline piece={p} busy={busy} save={save} />
    </TooltipProvider>,
  );
  return save;
}

describe("Who a founder post is for", () => {
  it("shows nothing on any other kind of piece", () => {
    const { container } = render(<PieceByline piece={piece({ kind: "post" })} busy={false} save={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("lets the author pick the founder and saves their id as byline_id", async () => {
    const save = show(piece());
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Who the post is for" }), "u2");
    expect(save).toHaveBeenCalledWith({ byline_id: "u2" });
  });

  it("shows the person already named and lets the choice be cleared", async () => {
    const save = show(piece({ byline: { id: "u1", name: "Rakesh" } }));
    const box = screen.getByRole("combobox", { name: "Who the post is for" });
    expect(box).toHaveValue("u1");
    await userEvent.selectOptions(box, "");
    expect(save).toHaveBeenCalledWith({ byline_id: null });
  });

  it("keeps showing a byline who is no longer in the team list", () => {
    show(piece({ byline: { id: "gone", name: "Former founder" } }));
    expect(screen.getByRole("combobox", { name: "Who the post is for" })).toHaveValue("gone");
    expect(screen.getByRole("option", { name: "Former founder" })).toBeInTheDocument();
  });

  it("is read-only for someone who may not edit, and says so when nobody is named", () => {
    show(piece({ can_edit: false }));
    expect(screen.getByText("No one named yet.")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("is read-only but shows the name when a reader opens a post that has one", () => {
    show(piece({ can_edit: false, byline: { id: "u1", name: "Rakesh" } }));
    expect(screen.getByText("Rakesh")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("is switched off while another save is running", () => {
    show(piece(), vi.fn(), true);
    expect(screen.getByRole("combobox", { name: "Who the post is for" })).toBeDisabled();
  });
});
