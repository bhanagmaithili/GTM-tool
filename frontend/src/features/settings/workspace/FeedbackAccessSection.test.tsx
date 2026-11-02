import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import type { SectionProps } from "../sectionProps";
import { FeedbackAccessSection } from "./FeedbackAccessSection";

const api = vi.hoisted(() => ({ query: {} as object, save: vi.fn(), switchAi: vi.fn(), keys: [] as object[], createKey: vi.fn(), revokeKey: vi.fn(), made: null as object | null }));

vi.mock("@/shared/api/generated/feedback/feedback", () => ({
  useGetFeedbackAccess: () => api.query,
  useSaveFeedbackAccess: () => ({ mutate: api.save, isPending: false }),
  useSwitchFeedbackAiRead: () => ({ mutate: api.switchAi, isPending: false }),
  useGetFeedbackKeys: () => ({ data: api.keys, isLoading: false }),
  useCreateFeedbackKey: (options: { mutation: { onSuccess: (key: object) => void } }) => ({
    mutate: (variables: object) => {
      api.createKey(variables);
      if (api.made) options.mutation.onSuccess(api.made);
    },
    isPending: false,
  }),
  useRevokeFeedbackKey: () => ({ mutate: api.revokeKey, isPending: false }),
  getGetFeedbackKeysQueryKey: () => ["keys"],
  getGetFeedbackAccessQueryKey: () => ["access"],
  getGetFeedbackSummaryQueryKey: () => ["summary"],
}));

const lists = { viewers: ["annie@beacon.li"], reviewers: ["rakesh@beacon.li", "sarthak@beacon.li"], approvers: ["rakesh@beacon.li"] };
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <FeedbackAccessSection {...({} as SectionProps)} />
    </QueryClientProvider>,
  );

describe("who can use the Feedback board", () => {
  beforeEach(() => {
    api.save.mockClear();
    api.switchAi.mockClear();
    api.createKey.mockClear();
    api.revokeKey.mockClear();
    api.keys = [];
    api.made = null;
  });

  it("an approver turns Sarthak into an approver with no code change", async () => {
    api.query = { data: { ...lists, can_edit: true, ai_read_enabled: false }, isLoading: false, isError: false };
    show();
    expect(screen.getByLabelText("Approvers")).toHaveValue("rakesh@beacon.li");
    expect(screen.queryByRole("button", { name: "Save who can use it" })).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Approvers"), ", sarthak@beacon.li");
    await userEvent.click(screen.getByRole("button", { name: "Save who can use it" }));
    expect(api.save).toHaveBeenCalledWith({ data: { approvers: ["rakesh@beacon.li", "sarthak@beacon.li"], reviewers: lists.reviewers, viewers: lists.viewers } });
  });

  it("anyone else on the board can read it but not change it", () => {
    api.query = { data: { ...lists, can_edit: false, ai_read_enabled: false }, isLoading: false, isError: false };
    show();
    expect(screen.getByLabelText("Approvers")).toBeDisabled();
    expect(screen.getAllByText("Only an approver can change this.")).toHaveLength(2);
  });

  it("an approver turns the AI read on, and it starts off", async () => {
    api.query = { data: { ...lists, can_edit: true, ai_read_enabled: false }, isLoading: false, isError: false };
    show();
    const toggle = screen.getByRole("switch", { name: "Read new feedback with AI" });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    await userEvent.click(toggle);
    expect(api.switchAi).toHaveBeenCalledWith({ data: { enabled: true } });
  });

  it("nobody else can turn the AI read on", () => {
    api.query = { data: { ...lists, can_edit: false, ai_read_enabled: false }, isLoading: false, isError: false };
    show();
    expect(screen.getByRole("switch", { name: "Read new feedback with AI" })).toBeDisabled();
  });

  it("an approver makes a key, sees it once, and can revoke it", async () => {
    api.query = { data: { ...lists, can_edit: true, ai_read_enabled: false }, isLoading: false, isError: false };
    api.made = { id: "k1", scope: "build", prefix: "bf_abcdefg", key: "bf_the_whole_secret", created_by: "Rakesh", created_at: "2026-11-02T10:00:00Z", last_used_at: null, revoked_at: null };
    show();
    expect(screen.getAllByText("None yet")).toHaveLength(2);
    await userEvent.click(screen.getAllByRole("button", { name: "Make a key" })[0]);
    expect(api.createKey).toHaveBeenCalledWith({ data: { scope: "build" } });
    expect(screen.getByText("bf_the_whole_secret")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByText("bf_the_whole_secret")).not.toBeInTheDocument();
  });

  it("shows which key is in place without showing the key, and revokes it", async () => {
    api.query = { data: { ...lists, can_edit: true, ai_read_enabled: false }, isLoading: false, isError: false };
    api.keys = [{ id: "k1", scope: "live", prefix: "bf_abcdefg", created_by: "Rakesh", created_at: "2026-11-02T10:00:00Z", last_used_at: null, revoked_at: null }, { id: "k0", scope: "build", prefix: "bf_oldoldol", created_by: "Rakesh", created_at: "2026-11-01T10:00:00Z", last_used_at: null, revoked_at: "2026-11-02T10:00:00Z" }];
    show();
    expect(screen.getByText("bf_abcdefg…")).toBeInTheDocument();
    expect(screen.queryByText("bf_oldoldol…")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Revoke" }));
    expect(api.revokeKey).toHaveBeenCalledWith({ keyId: "k1" });
  });

  it("nobody but an approver sees the keys", () => {
    api.query = { data: { ...lists, can_edit: false, ai_read_enabled: false }, isLoading: false, isError: false };
    show();
    expect(screen.queryByText("Keys for build sessions and the deploy check")).not.toBeInTheDocument();
  });

  it("an admin who isn't named is told so, and sees none of the names", () => {
    api.query = { data: undefined, isLoading: false, isError: true, error: new ApiError(403, "Forbidden") };
    show();
    expect(screen.getByText("You aren't named on the Feedback board")).toBeInTheDocument();
    expect(screen.queryByText(/rakesh@beacon.li/)).not.toBeInTheDocument();
  });
});
