import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { CommandPalette } from "./CommandPalette";

const search = vi.hoisted(() => ({ globalSearch: vi.fn() }));
vi.mock("@/shared/api/legacy", () => ({ globalSearch: search.globalSearch }));
const me = vi.hoisted(() => ({ data: { is_admin: true, view_only: false, capabilities: [] as string[], home_workspace: "sales" } }));
vi.mock("@/shared/session/me", () => ({ useMe: () => me }));
vi.mock("@/shared/session/workspace", () => ({ useWorkingIn: () => "sales", WORKSPACE_HEADER: "X-Workspace" }));
vi.mock("@/shared/session/theme", () => ({ useTheme: () => ["light", vi.fn()] }));
vi.mock("@/features/zippy/context", () => ({ useZippy: () => ({ setOpen: vi.fn() }) }));

// cmdk measures its list and scrolls the picked row into view.
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
Element.prototype.scrollIntoView = vi.fn();

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TooltipProvider>
          <CommandPalette open onOpenChange={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const nothing = () => screen.queryByText(/^Nothing matches/);

describe("the ⌘K search", () => {
  beforeEach(() => {
    search.globalSearch.mockReset();
    me.data = { is_admin: true, view_only: false, capabilities: [], home_workspace: "sales" };
  });

  it("finds settings after a slash, by setting name, and asks the server for no records", async () => {
    show();
    await userEvent.type(screen.getByRole("combobox"), "/warm-up");
    const row = await screen.findByRole("option", { name: /Warm-up/ });
    expect(row).toHaveTextContent("My outreach inboxes");
    expect(search.globalSearch).not.toHaveBeenCalled();
    expect(screen.queryByText("Go to")).toBeNull();
  });

  it("leaves admin-only settings out for a rep", async () => {
    me.data = { is_admin: false, view_only: false, capabilities: [], home_workspace: "sales" };
    show();
    await userEvent.type(screen.getByRole("combobox"), "/danger");
    expect(await screen.findByText("No setting matches “danger”")).toBeInTheDocument();
  });

  it("says Searching… alone until the answer arrives, then Nothing matches only if it is empty", async () => {
    let answer: (value: unknown) => void = () => undefined;
    search.globalSearch.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    show();
    await userEvent.type(screen.getByRole("combobox"), "Verint");
    expect(await screen.findByText("Searching…")).toBeInTheDocument();
    expect(nothing()).toBeNull();
    answer({ query: "Verint", sections: [] });
    expect(await screen.findByText("Nothing matches “Verint”")).toBeInTheDocument();
    expect(screen.queryByText("Searching…")).toBeNull();
  });

  it("keeps Searching… for a new word even when the last answer is still on screen", async () => {
    search.globalSearch.mockResolvedValueOnce({ query: "Verint", sections: [{ key: "companies", label: "Accounts", items: [{ id: "1", kind: "company", title: "Verint", link: "/accounts/1" }] }] });
    show();
    const box = screen.getByRole("combobox");
    await userEvent.type(box, "Verint");
    expect(await screen.findByText("Verint")).toBeInTheDocument();
    search.globalSearch.mockReturnValue(new Promise(() => undefined));
    await userEvent.type(box, "x");
    expect(await screen.findByText("Searching…")).toBeInTheDocument();
    expect(nothing()).toBeNull();
  });

  it("claims nothing when the search fails", async () => {
    search.globalSearch.mockRejectedValue(new Error("down"));
    show();
    await userEvent.type(screen.getByRole("combobox"), "Verint");
    expect(await screen.findByText(/The search didn’t answer/)).toBeInTheDocument();
    expect(nothing()).toBeNull();
  });
});
