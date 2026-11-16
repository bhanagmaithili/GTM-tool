import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CommunityWatchList } from "@/shared/api/generated/model";
import { CommunityWatchCard } from "./CommunityWatchCard";

const api = vi.hoisted(() => ({ data: null as unknown, add: vi.fn(), change: vi.fn(), remove: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/community/community", () => ({
  useListWatch: () => ({ data: api.data, isLoading: false, error: null }),
  getListWatchQueryKey: () => ["community-watch"],
  useAddWatch: () => ({ mutateAsync: api.add, isPending: false }),
  useChangeWatch: () => ({ mutateAsync: api.change, isPending: false }),
  useRemoveWatch: () => ({ mutateAsync: api.remove, isPending: false }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Harika" }] }) }));

const list = (can_edit: boolean): CommunityWatchList => ({
  can_edit,
  entries: [{ id: "w1", name: "r/sales", kind: "subreddit", url: "https://reddit.com/r/sales", keywords: "implementation timelines\nCPQ", answerer_role: "named_answerer", answerer: null, answerer_now: { id: "u1", name: "Harika" }, active: true, updated_at: "2026-11-17T10:00:00" }],
}); // prettier-ignore

describe("Settings: Community watch list", () => {
  beforeEach(() => {
    for (const mock of [api.add, api.change, api.remove]) mock.mockReset().mockResolvedValue(list(true));
    api.data = list(true);
  });

  it("lists each community with its topics and who answers there", () => {
    render(<CommunityWatchCard />);
    expect(screen.getByText("r/sales")).toBeTruthy();
    expect(screen.getByText(/Topics: implementation timelines, CPQ/)).toBeTruthy();
    expect(screen.getByText(/Answers: Harika/)).toBeTruthy();
  });

  it("will not add a community without a web link, then adds it with its answerer", async () => {
    render(<CommunityWatchCard />);
    fireEvent.click(screen.getByRole("button", { name: /Add a community/ }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "r/revops" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.add).not.toHaveBeenCalled();
    expect(screen.getByText("Paste the community's web link")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Link"), { target: { value: "https://reddit.com/r/revops" } });
    fireEvent.change(screen.getByLabelText("Who answers here"), { target: { value: "user:u1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.add).toHaveBeenCalledWith({ data: expect.objectContaining({ name: "r/revops", answerer_user_id: "u1", answerer_role: null, active: true }) }));
  });

  it("is read only for someone who cannot change it", () => {
    api.data = list(false);
    render(<CommunityWatchCard />);
    expect(screen.queryByRole("button", { name: /Add a community/ })).toBeNull();
    expect(screen.getByText(/Only admins and the head of marketing/)).toBeTruthy();
  });
});
