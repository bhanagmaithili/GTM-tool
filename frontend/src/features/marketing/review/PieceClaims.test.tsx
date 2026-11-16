import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PieceClaims } from "./PieceClaims";

const api = vi.hoisted(() => ({ list: vi.fn() }));
vi.mock("../claims/claimsApi", () => ({ useClaims: () => ({ data: api.list() }) }));

const claim = (id: string, text: string, status = "approved") => ({ id, competitor: "Rival Co", claim: text, status, usable: status === "approved" });
const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", kind: "comparison_page", can_edit: true, claims: [], ...over }) as unknown as ContentPieceDetail;

function show(p: ContentPieceDetail, save = vi.fn()) {
  render(
    <TooltipProvider>
      <PieceClaims piece={p} busy={false} save={save} />
    </TooltipProvider>,
  );
  return save;
}

describe("Competitor claims on a piece", () => {
  beforeEach(() => api.list.mockReset().mockReturnValue([claim("c1", "Rival Co charges per seat"), claim("c2", "Rival Co has no SSO")]));

  it("shows nothing on a piece that is not a comparison page and links no claim", () => {
    const { container } = render(<PieceClaims piece={piece({ kind: "post" })} busy={false} save={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("offers the approved claims and links one", async () => {
    const save = show(piece());
    await userEvent.click(screen.getByRole("checkbox", { name: /charges per seat/ }));
    expect(save).toHaveBeenCalledWith({ claim_ids: ["c1"] });
  });

  it("unlinks one and keeps the others", async () => {
    const save = show(piece({ claims: [claim("c1", "Rival Co charges per seat"), claim("c2", "Rival Co has no SSO")] }));
    await userEvent.click(screen.getByRole("checkbox", { name: /charges per seat/ }));
    expect(save).toHaveBeenCalledWith({ claim_ids: ["c2"] });
  });

  it("warns that a linked claim that is waiting or expired blocks approval", () => {
    show(piece({ claims: [claim("c3", "Rival Co is slow", "draft"), claim("c4", "Rival Co has no API", "expired")] }));
    expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual([
      "“Rival Co is slow” is not approved yet: it blocks approval until you remove it or it is approved again.",
      "“Rival Co has no API” is expired: it blocks approval until you remove it or it is approved again.",
    ]);
  });

  it("lets you remove a linked claim that has expired, so the page is not stuck", async () => {
    const save = show(piece({ claims: [claim("c1", "Rival Co charges per seat"), claim("c4", "Rival Co has no API", "expired")] }));
    await userEvent.click(screen.getByRole("button", { name: /Remove “Rival Co has no API”/ }));
    expect(save).toHaveBeenCalledWith({ claim_ids: ["c1"] });
  });

  it("is read-only when you may not edit the piece", () => {
    show(piece({ can_edit: false, claims: [claim("c1", "Rival Co charges per seat")] }));
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.getByText("Rival Co charges per seat")).toBeInTheDocument();
  });
});
