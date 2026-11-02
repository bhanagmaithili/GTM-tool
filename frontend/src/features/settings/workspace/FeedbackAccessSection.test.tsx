import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import type { SectionProps } from "../sectionProps";
import { FeedbackAccessSection } from "./FeedbackAccessSection";

const api = vi.hoisted(() => ({ query: {} as object, save: vi.fn() }));

vi.mock("@/shared/api/generated/feedback/feedback", () => ({
  useGetFeedbackAccess: () => api.query,
  useSaveFeedbackAccess: () => ({ mutate: api.save, isPending: false }),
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
  beforeEach(() => api.save.mockClear());

  it("an approver turns Sarthak into an approver with no code change", async () => {
    api.query = { data: { ...lists, can_edit: true }, isLoading: false, isError: false };
    show();
    expect(screen.getByLabelText("Approvers")).toHaveValue("rakesh@beacon.li");
    expect(screen.queryByRole("button", { name: "Save who can use it" })).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Approvers"), ", sarthak@beacon.li");
    await userEvent.click(screen.getByRole("button", { name: "Save who can use it" }));
    expect(api.save).toHaveBeenCalledWith({ data: { approvers: ["rakesh@beacon.li", "sarthak@beacon.li"], reviewers: lists.reviewers, viewers: lists.viewers } });
  });

  it("anyone else on the board can read it but not change it", () => {
    api.query = { data: { ...lists, can_edit: false }, isLoading: false, isError: false };
    show();
    expect(screen.getByLabelText("Approvers")).toBeDisabled();
    expect(screen.getByText("Only an approver can change this.")).toBeInTheDocument();
  });

  it("an admin who isn't named is told so, and sees none of the names", () => {
    api.query = { data: undefined, isLoading: false, isError: true, error: new ApiError(403, "Forbidden") };
    show();
    expect(screen.getByText("You aren't named on the Feedback board")).toBeInTheDocument();
    expect(screen.queryByText(/rakesh@beacon.li/)).not.toBeInTheDocument();
  });
});
