import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import FeedbackPage from "./FeedbackPage";

const api = vi.hoisted(() => ({
  summary: { can_review: true, new: 1 },
  items: [] as object[],
  params: [] as object[],
  mutate: vi.fn(),
  audio: vi.fn(async (_url: string) => new Blob(["sound"])),
}));

vi.mock("@/shared/api/generated/feedback/feedback", () => ({
  useGetFeedbackSummary: () => ({ data: api.summary, isSuccess: true, isLoading: false }),
  useGetFeedback: (params: object, options: { query: { enabled: boolean } }) => {
    api.params.push(params);
    if (!options.query.enabled) return { data: undefined, isLoading: false, isError: false };
    return { data: { items: api.items, total: api.items.length, limit: 50, offset: 0, counts: { new: 1, in_progress: 2, done: 3 } }, isLoading: false, isError: false };
  },
  useChangeFeedback: () => ({ mutate: api.mutate, isPending: false }),
  getGetFeedbackAudioUrl: (id: string) => `/api/v2/feedback/${id}/audio`,
  getGetFeedbackQueryKey: () => ["/api/v2/feedback"],
  getGetFeedbackSummaryQueryKey: () => ["/api/v2/feedback/summary"],
}));

vi.mock("@/shared/api/http", async (original) => ({ ...(await original<object>()), apiBlob: api.audio }));

const item = (fields: object = {}) => ({
  id: "f1", sender: "Ada Rep", viewing_as: null, page: "/deals/d1", text: "The filter forgets.", has_audio: false, transcript: null, transcript_status: null, transcript_error: null, status: "new", note: null, handled_by: null, handled_at: null, created_at: "2026-11-02T10:00:00Z", ...fields,
}); // prettier-ignore

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <FeedbackPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("FeedbackPage", () => {
  beforeEach(() => {
    api.summary = { can_review: true, new: 1 };
    api.items = [item()];
    api.params = [];
    api.mutate.mockClear();
    URL.createObjectURL = vi.fn(() => "blob:note");
  });

  it("tells anyone else it isn't for them, and asks for nothing", () => {
    api.summary = { can_review: false, new: 0 };
    show();
    expect(screen.getByText("This page isn't part of your account")).toBeInTheDocument();
    expect(screen.queryByText("The filter forgets.")).not.toBeInTheDocument();
  });

  it("shows who, which page, and the words, with a link back to the page", () => {
    show();
    expect(screen.getByText("Ada Rep")).toBeInTheDocument();
    expect(screen.getByText("The filter forgets.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "/deals/d1" })).toHaveAttribute("href", "/deals/d1");
  });

  it("doesn't make a link of a page that isn't one of ours", () => {
    api.items = [item({ page: "//evil.example/x" })];
    show();
    expect(screen.getByText("//evil.example/x")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "//evil.example/x" })).not.toBeInTheDocument();
  });

  it("marks who was viewing as whom", () => {
    api.items = [item({ sender: "Annie Gupta", viewing_as: "Ada Rep" })];
    show();
    expect(screen.getByText("Annie Gupta")).toBeInTheDocument();
    expect(screen.getByText("Viewing as Ada Rep")).toBeInTheDocument();
  });

  it("changes the status and saves a note when you leave the box", async () => {
    show();
    await userEvent.click(screen.getByRole("radio", { name: "In progress" }));
    expect(api.mutate).toHaveBeenCalledWith({ feedbackId: "f1", data: { status: "in_progress" } });

    await userEvent.type(screen.getByLabelText("Note"), " On it ");
    await userEvent.tab();
    expect(api.mutate).toHaveBeenCalledWith({ feedbackId: "f1", data: { note: "On it" } });
  });

  it("plays a voice note and shows its words, or says what became of them", async () => {
    api.items = [item({ id: "f2", text: null, has_audio: true, transcript: "Spoken words.", transcript_status: "done" }), item({ id: "f3", text: null, has_audio: true, transcript_status: "pending" }), item({ id: "f4", text: null, has_audio: true, transcript_status: "failed", transcript_error: "This couldn't be written out." })];
    show();
    expect(screen.getByText("Spoken words.")).toBeInTheDocument();
    expect(screen.getByText(/Being written out/)).toBeInTheDocument();
    expect(screen.getByText(/This couldn't be written out. You can still play it./)).toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: "Play the voice note" })[0]);
    await waitFor(() => expect(api.audio).toHaveBeenCalledWith("/api/v2/feedback/f2/audio"));
    expect(await screen.findByLabelText("Voice note")).toHaveAttribute("src", "blob:note");
  });

  it("filters by status, showing each count", async () => {
    show();
    await userEvent.click(screen.getByRole("radio", { name: "Done · 3" }));
    expect(api.params[api.params.length - 1]).toMatchObject({ status: "done", offset: 0 });
  });
});
