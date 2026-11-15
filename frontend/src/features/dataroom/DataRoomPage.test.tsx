import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { LibraryItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import DataRoomPage from "./DataRoomPage";

const ITEM = (over: Partial<LibraryItem>): LibraryItem => ({
  id: "i1", title: "Deck", url: "https://docs.google.com/presentation/d/abcdefghijkl/edit", preview_url: null, kind: "slides", thumbnail_url: null, category: "decks", description: null,
  stages: [], tags: [], internal: false, pinned: false, scope: "sales", motion: null, from_drive: false, uses: 0, last_used_at: null, created_by: null,
  created_at: "2026-10-01T00:00:00Z", updated_at: "2026-10-01T00:00:00Z", ...over,
});
const library = vi.hoisted(() => ({ items: [] as unknown[], admin: false }));

vi.mock("./useLibrary", () => ({
  useLibrary: () => ({
    query: { isLoading: false, error: null },
    items: library.items,
    categories: [{ value: "decks", label: "Decks", color: "green", hint: null, flags: {}, items: null }],
    stages: [{ id: "poc_wip", label: "POC WIP", group: "active" }],
    labels: { category: () => "Decks", stage: (id: string) => id },
  }),
  useLibraryActions: () => ({ previewed: vi.fn(), pin: vi.fn(), copy: vi.fn(), open: vi.fn(), remove: vi.fn(), save: vi.fn() }),
}));
vi.mock("./playbookLinks", () => ({ usePlaybook: () => ({ status: "missing" }), playbookMatches: () => [] }));
vi.mock("./ZippyReads", () => ({ ZippyReads: () => <p>Zippy has read the Data room</p> }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { workspaces: ["sales", "partner"], is_admin: library.admin } }) }));

const open = (path: string) =>
  render(
    <TooltipProvider>
      <MemoryRouter initialEntries={[path]}>
        <DataRoomPage />
      </MemoryRouter>
    </TooltipProvider>,
  );

describe("the Data room page in each workspace", () => {
  it("in Partnerships has no sales playbook or Zippy line, and tags partner and shared items", () => {
    library.items = [ITEM({ id: "a", title: "Partner program", scope: "partner" }), ITEM({ id: "b", title: "Common intro", scope: "shared" })];
    open("/partners/data-room");

    expect(screen.queryByRole("tab", { name: /Sales playbook/ })).toBeNull();
    expect(screen.queryByText(/Zippy has read/)).toBeNull();
    expect(screen.getByText("Partnerships")).toBeInTheDocument();
    expect(screen.getByText("Both")).toBeInTheDocument();
    expect(screen.queryByText("Deal stage")).toBeNull();
  });

  it("in Sales keeps the playbook and Zippy line, and shows no badge on a Sales item", () => {
    library.items = [ITEM({ id: "c", title: "Sales deck" })];
    open("/data-room");

    expect(screen.getByRole("tab", { name: /Sales playbook/ })).toBeInTheDocument();
    expect(screen.getByText(/Zippy has read/)).toBeInTheDocument();
    expect(screen.queryByText("Partnerships")).toBeNull();
    expect(screen.queryByText("Both")).toBeNull();
  });

  it("in Partnerships shows no Add, Edit, Remove or Pin to someone who is not an admin, but still Copy link and Open", () => {
    library.admin = false;
    library.items = [ITEM({ id: "a", title: "Partner program", scope: "partner" })];
    open("/partners/data-room");

    expect(screen.queryByRole("button", { name: /^Add/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /More for/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Copy the link to Partner program/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Open Partner program/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Preview Partner program/ }));
    expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Pin to the top/ })).toBeNull();
  });

  it("in Partnerships gives an admin Add, the item menu, and Edit in the preview", () => {
    library.admin = true;
    library.items = [ITEM({ id: "a", title: "Partner program", scope: "partner" })];
    open("/partners/data-room");

    expect(screen.getByRole("button", { name: /^Add/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /More for Partner program/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Preview Partner program/ }));
    expect(screen.getByRole("button", { name: /Edit/ })).toBeInTheDocument();
    library.admin = false;
  });

  it("in Sales a non-admin keeps Add and the item menu, as before", () => {
    library.admin = false;
    library.items = [ITEM({ id: "c", title: "Sales deck" })];
    open("/data-room");

    expect(screen.getByRole("button", { name: /^Add/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /More for Sales deck/ })).toBeInTheDocument();
  });
});
