import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { TagsRow } from "./TagsRow";

const api = vi.hoisted(() => ({ on: vi.fn(), list: vi.fn(), preview: vi.fn(), apply: vi.fn(), remove: vi.fn(), create: vi.fn() }));
vi.mock("@/shared/api/generated/tags/tags", () => ({ getTagsOn: api.on, listTags: api.list, previewApply: api.preview, applyTag: api.apply, removeTag: api.remove, createTag: api.create }));

const tag = { id: "t1", name: "Priority", shared: false, mine: true, owner: null, accounts: 0, people: 0 };

function show(props: { accountId?: string; prospectId?: string }) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <TagsRow {...props} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("tags on a record", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.list.mockResolvedValue([tag]);
    api.on.mockResolvedValue({ accounts: { a1: [] }, prospects: { p1: [{ tag_id: "t1", name: "Priority", shared: false, mine: true, inherited: true }] } });
    api.apply.mockResolvedValue({ added: 1, already: 0, cleared_exclusions: 0 });
    api.remove.mockResolvedValue({ removed: 0, excluded: 1 });
  });

  it("shows a person's inherited tag, and its x takes it off just them", async () => {
    show({ prospectId: "p1" });
    fireEvent.click(await screen.findByRole("button", { name: "Take Priority off this person only" }));
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith("t1", { account_ids: [], prospect_ids: ["p1"] }));
  });

  it("tags an account straight away when nobody was taken off the tag before", async () => {
    api.preview.mockResolvedValue({ accounts: 1, already_tagged: 0, people_excluded: 0 });
    show({ accountId: "a1" });
    fireEvent.click(await screen.findByRole("button", { name: /Tag/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Priority" }));
    await waitFor(() => expect(api.apply).toHaveBeenCalledWith("t1", { account_ids: ["a1"], prospect_ids: [], include_excluded: false }));
  });

  it("asks first when people at the account were taken off the tag before", async () => {
    api.preview.mockResolvedValue({ accounts: 1, already_tagged: 0, people_excluded: 2 });
    show({ accountId: "a1" });
    fireEvent.click(await screen.findByRole("button", { name: /Tag/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Priority" }));
    expect(await screen.findByText(/2 people at this account were taken off this tag before/)).toBeInTheDocument();
    expect(api.apply).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Add to everyone" }));
    await waitFor(() => expect(api.apply).toHaveBeenCalledWith("t1", { account_ids: ["a1"], prospect_ids: [], include_excluded: true }));
  });
});
