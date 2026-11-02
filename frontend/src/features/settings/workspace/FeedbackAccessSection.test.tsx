import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import type { SectionProps } from "../sectionProps";
import { FeedbackAccessSection } from "./FeedbackAccessSection";

const api = vi.hoisted(() => ({ query: {} as object, save: vi.fn(), switchAi: vi.fn() }));

vi.mock("@/shared/api/generated/feedback/feedback", () => ({
  useGetFeedbackAccess: () => api.query,
  useSaveFeedbackAccess: () => ({ mutate: api.save, isPending: false }),
  useSwitchFeedbackAiRead: () => ({ mutate: api.switchAi, isPending: false }),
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

  it("an admin who isn't named is told so, and sees none of the names", () => {
    api.query = { data: undefined, isLoading: false, isError: true, error: new ApiError(403, "Forbidden") };
    show();
    expect(screen.getByText("You aren't named on the Feedback board")).toBeInTheDocument();
    expect(screen.queryByText(/rakesh@beacon.li/)).not.toBeInTheDocument();
  });
});
