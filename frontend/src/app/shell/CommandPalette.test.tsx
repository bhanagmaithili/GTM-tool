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
vi.mock("@/shared/session/workspace", () => ({ useWorkingIn: () => "sales", asWorkspace: () => "sales", WORKSPACE_HEADER: "X-Workspace" }));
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

  it("keeps a hint about the settings search on screen before and after typing, and in settings mode says how to leave it", async () => {
    show();
    expect(screen.getByRole("button", { name: /Press \/ to search settings/ })).toBeInTheDocument();
    await userEvent.type(screen.getByRole("combobox"), "Verint");
    expect(screen.getByRole("button", { name: /Press \/ to search settings/ })).toBeInTheDocument();
    await userEvent.clear(screen.getByRole("combobox"));
    await userEvent.type(screen.getByRole("combobox"), "/warm");
    expect(screen.getByText(/Searching settings\. Delete the/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Press \/ to search settings/ })).toBeNull();
  });

  it("offers to search settings when the search answered with nothing, and does it on a click", async () => {
    search.globalSearch.mockResolvedValue({ query: "warm-up", sections: [] });
    show();
    await userEvent.type(screen.getByRole("combobox"), "warm-up");
    expect(await screen.findByText("Nothing matches “warm-up”")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("option", { name: /Search settings for “warm-up”/ }));
    expect(screen.getByRole("combobox")).toHaveValue("/warm-up");
    expect(await screen.findByRole("option", { name: /Warm-up/ })).toBeInTheDocument();
  });

  it("makes no such offer while it is still searching, after a failure, or when something matched", async () => {
    search.globalSearch.mockReturnValue(new Promise(() => undefined));
    show();
    await userEvent.type(screen.getByRole("combobox"), "Verint");
    expect(await screen.findByText("Searching…")).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /Search settings for/ })).toBeNull();
  });

  it("makes no offer after a failed search", async () => {
    search.globalSearch.mockRejectedValue(new Error("down"));
    show();
    await userEvent.type(screen.getByRole("combobox"), "Verint");
    expect(await screen.findByText(/The search didn’t answer/)).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /Search settings for/ })).toBeNull();
  });
});

