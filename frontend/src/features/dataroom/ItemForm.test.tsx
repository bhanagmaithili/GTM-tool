import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { LibraryItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ItemForm } from "./ItemForm";

vi.mock("@/shared/api/generated/library/library", () => ({ useInspectLibraryLink: () => ({ data: undefined }) }));

const ITEM: LibraryItem = {
  id: "i1", title: "Pricing deck", url: "https://docs.google.com/presentation/d/abcdefghijkl/edit", preview_url: null, kind: "slides", thumbnail_url: null,
  category: "decks", description: null, stages: ["poc_wip", "infosec_review"], tags: [], internal: false, pinned: false, uses: 0, last_used_at: null,
  created_by: null, created_at: "2026-10-01T00:00:00Z", updated_at: "2026-10-01T00:00:00Z",
};

function show(save: () => Promise<LibraryItem>, onSaved?: (item: LibraryItem) => void) {
  render(
    <TooltipProvider>
      <ItemForm
        item={ITEM}
        categories={[{ value: "decks", label: "Decks", color: "green", hint: null, flags: {}, items: null }]}
        // infosec_review was removed from the pipeline after the deck was filed under it.
        stages={[{ id: "poc_wip", label: "POC WIP", group: "active" }]}
        fallback={{ category: null, stages: [] }}
        save={save}
        onClose={vi.fn()}
        onSaved={onSaved}
      />
    </TooltipProvider>,
  );
}

describe("ItemForm", () => {
  it("drops a stage the pipeline no longer has, so an item filed under it can still be saved", async () => {
    const save = vi.fn().mockResolvedValue(ITEM);
    show(save, vi.fn());

    await userEvent.clear(screen.getByLabelText("Title"));
    await userEvent.type(screen.getByLabelText("Title"), "Pricing deck 2027");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(save).toHaveBeenCalledWith("i1", expect.objectContaining({ title: "Pricing deck 2027", stages: ["poc_wip"] }));
  });

  it("saves even when nobody listens for the saved item", async () => {
    const save = vi.fn().mockResolvedValue(ITEM);
    show(save);

    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(save).toHaveBeenCalledTimes(1);
  });
});
