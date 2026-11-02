import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import FeedbackPage from "./FeedbackPage";

const APPROVER = { can_see: true, can_review: true, can_approve: true, to_do: 1, ai_read_on: false };
const REVIEWER = { can_see: true, can_review: true, can_approve: false, to_do: 1, ai_read_on: false };
const VIEWER = { can_see: true, can_review: false, can_approve: false, to_do: 0, ai_read_on: false };

const api = vi.hoisted(() => ({
  summary: {} as object,
  items: [] as object[],
  activity: [] as object[],
  params: [] as object[],
  move: vi.fn(),
  edit: vi.fn(),
  duplicate: vi.fn(),
  comment: vi.fn(),
  dismiss: vi.fn(),
  readAgain: vi.fn(),
  audio: vi.fn(async (_url: string) => new Blob(["sound"])),
}));

vi.mock("@/shared/api/generated/feedback/feedback", () => ({
  useGetFeedbackSummary: () => ({ data: api.summary, isSuccess: true, isLoading: false }),
  useGetFeedback: (params: object, options: { query: { enabled: boolean } }) => {
    api.params.push(params);
    if (!options.query.enabled) return { data: undefined, isLoading: false, isError: false };
    return { data: { items: api.items, total: api.items.length, limit: 50, offset: 0, counts: { review: 1, roadmap: 2, ready: 3, live: 4, closed: 5 } }, isLoading: false, isError: false };
  },
  useGetFeedbackActivity: () => ({ data: api.activity, isLoading: false }),
  useGetOpenFeedback: () => ({ data: [{ id: "main", heading: "The main task" }] }),
  useMoveFeedback: () => ({ mutate: api.move, isPending: false }),
  useEditFeedback: () => ({ mutate: api.edit, isPending: false }),
  useMarkFeedbackDuplicate: () => ({ mutate: api.duplicate, isPending: false }),
  useCommentOnFeedback: () => ({ mutate: api.comment, isPending: false }),
  useDismissFeedbackDuplicate: () => ({ mutate: api.dismiss, isPending: false }),
  useReadFeedbackAgain: () => ({ mutate: api.readAgain, isPending: false }),
  getGetFeedbackAudioUrl: (id: string) => `/api/v2/feedback/${id}/audio`,
  getGetFeedbackQueryKey: () => ["/api/v2/feedback"],
  getGetFeedbackSummaryQueryKey: () => ["/api/v2/feedback/summary"],
  getGetFeedbackActivityQueryKey: (id: string) => [`/api/v2/feedback/${id}/activity`],
}));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<object>()), apiBlob: api.audio }));

const item = (fields: object = {}) => ({
  id: "f1", heading: "The filter forgets", sender: "Ada Rep", viewing_as: null, page: "/deals/d1", text: "The filter forgets.", has_audio: false, transcript: null, transcript_status: null, transcript_error: null, stage: "review", track: null, category: null, title: null,
  proposed_solution: null, approved_solution: null, approved_by: null, approved_at: null, due_at: null, duplicate_of: null, suggested_duplicate_of: null, suggested_duplicate_reason: null, ai_read_at: null, also_raised_by: [], branch: null, commit_sha: null, what_changed: null, where_to_check: null, blocked_question: null, live_at: null, comments: 0, created_at: "2026-11-02T10:00:00Z", ...fields,
}); // prettier-ignore

const show = (path = "/feedback") =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <FeedbackPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );

const buttons = () =>
  screen
    .queryAllByRole("button")
    .map((button) => button.textContent ?? "")
    .filter((label) => !/comment|history/i.test(label));

describe("the Feedback board", () => {
  beforeEach(() => {
    api.summary = APPROVER;
    api.items = [item()];
    api.activity = [];
    api.params = [];
    [api.move, api.edit, api.duplicate, api.comment, api.dismiss, api.readAgain].forEach((mock) => mock.mockClear());
    URL.createObjectURL = vi.fn(() => "blob:note");
  });

  it("tells anyone else it isn't for them, and asks for nothing", () => {
    api.summary = { ...VIEWER, can_see: false };
    show();
    expect(screen.getByText("This page isn't part of your account")).toBeInTheDocument();
    expect(screen.queryByText("The filter forgets.")).not.toBeInTheDocument();
    expect(api.params[0]).toMatchObject({ tab: "review" });
  });

  it("has the five tabs with their counts, and opens the one in the link", async () => {
    show("/feedback?tab=roadmap");
    expect(screen.getByRole("tab", { name: "Roadmap 2" })).toHaveAttribute("aria-selected", "true");
    for (const name of ["Review 1", "Ready for development 3", "Live 4", "Ignored and duplicates 5"]) expect(screen.getByRole("tab", { name })).toBeInTheDocument();
    expect(api.params[api.params.length - 1]).toMatchObject({ tab: "roadmap", offset: 0 });

    await userEvent.click(screen.getByRole("tab", { name: "Live 4" }));
    await waitFor(() => expect(api.params[api.params.length - 1]).toMatchObject({ tab: "live" }));
  });

  it("shows what they said, who, where, and a link back to the page", () => {
    show();
    expect(screen.getByRole("heading", { name: "The filter forgets" })).toBeInTheDocument();
    expect(screen.getByText("The filter forgets.")).toBeInTheDocument();
    expect(screen.getByText("Ada Rep")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "/deals/d1" })).toHaveAttribute("href", "/deals/d1");
  });

  it("doesn't make a link of a page that isn't one of ours, and marks who was viewing as whom", () => {
    api.items = [item({ page: "//evil.example/x", sender: "Annie Gupta", viewing_as: "Ada Rep" })];
    show();
    expect(screen.queryByRole("link", { name: "//evil.example/x" })).not.toBeInTheDocument();
    expect(screen.getByText("Viewing as Ada Rep")).toBeInTheDocument();
  });

  describe("who sees which actions", () => {
    it("a reviewer in Review", () => {
      api.summary = REVIEWER;
      show();
      expect(buttons()).toEqual(["Fix on priority", "Add to roadmap", "Duplicate", "Ignore"]);
    });

    it("someone who can only see gets none of them, and no boxes to edit", () => {
      api.summary = VIEWER;
      api.items = [item({ proposed_solution: "Keep it in the address." })];
      show();
      expect(buttons()).toEqual([]);
      expect(screen.queryByLabelText("Proposed solution")).not.toBeInTheDocument();
      expect(screen.getByText("Keep it in the address.")).toBeInTheDocument();
    });

    it("on the roadmap, a reviewer asks and an approver approves", () => {
      api.summary = REVIEWER;
      api.items = [item({ stage: "roadmap" })];
      const { unmount } = show();
      expect(buttons()).toEqual(["Ask for approval", "Duplicate", "Ignore"]);
      unmount();
      api.summary = APPROVER;
      show();
      expect(buttons()).toEqual(["Approve for development", "Duplicate", "Ignore"]);
    });

    it("waiting for approval, only an approver can do anything", () => {
      api.summary = REVIEWER;
      api.items = [item({ stage: "waiting_approval" })];
      const { unmount } = show();
      expect(buttons()).toEqual([]);
      unmount();
      api.summary = APPROVER;
      show();
      expect(buttons()).toEqual(["Approve", "Send back"]);
    });

    it("only an approver can stop work being built", () => {
      api.items = [item({ stage: "building" })];
      const { unmount } = show();
      expect(buttons()).toEqual(["Stop and send back"]);
      unmount();
      api.summary = REVIEWER;
      show();
      expect(buttons()).toEqual([]);
    });

    it("nobody moves built work by hand", () => {
      api.items = [item({ stage: "built" })];
      show();
      expect(buttons()).toEqual([]);
    });

    it.each([
      ["live", "Reopen"],
      ["ignored", "Restore"],
      ["duplicate", "Not a duplicate"],
    ])("%s can be brought back", (stage, label) => {
      api.summary = REVIEWER;
      api.items = [item({ stage })];
      show();
      expect(buttons()).toEqual([label]);
    });
  });

  it("each button asks for its own move", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Add to roadmap" }));
    expect(api.move).toHaveBeenCalledWith({ feedbackId: "f1", data: { action: "add_to_roadmap" } });
    await userEvent.click(screen.getByRole("button", { name: "Fix on priority" }));
    expect(api.move).toHaveBeenCalledWith({ feedbackId: "f1", data: { action: "fix_on_priority" } });
  });

  it("marks a duplicate of a task you pick, and needs one picked", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Duplicate" }));
    const confirm = screen.getByRole("button", { name: "Mark as a duplicate" });
    expect(confirm).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Same as"), "main");
    await userEvent.click(confirm);
    expect(api.duplicate.mock.calls[0][0]).toEqual({ feedbackId: "f1", data: { of: "main" } });
  });

  it("saves the title and the solution when you leave the box, and the category when you pick it", async () => {
    show();
    await userEvent.type(screen.getByLabelText("Title"), " Filter forgets ");
    await userEvent.tab();
    expect(api.edit).toHaveBeenCalledWith({ feedbackId: "f1", data: { title: "Filter forgets" } });
    await userEvent.selectOptions(screen.getByLabelText("Category"), "bug");
    expect(api.edit).toHaveBeenCalledWith({ feedbackId: "f1", data: { category: "bug" } });
    await userEvent.type(screen.getByLabelText("Proposed solution"), "Keep it in the address.");
    await userEvent.tab();
    expect(api.edit).toHaveBeenCalledWith({ feedbackId: "f1", data: { proposed_solution: "Keep it in the address." } });
  });

  it("doesn't save a box you left unchanged", async () => {
    show();
    await userEvent.click(screen.getByLabelText("Title"));
    await userEvent.tab();
    expect(api.edit).not.toHaveBeenCalled();
  });

  it("once it's approved, shows the approved solution and when it's due, with no boxes to change it", () => {
    api.items = [item({ stage: "ready", proposed_solution: "Old words", approved_solution: "Approved words", approved_by: "Rakesh V", approved_at: "2026-11-02T10:00:00Z", due_at: new Date(Date.now() + 5 * 3_600_000).toISOString() })];
    show();
    expect(screen.getByText("Approved words")).toBeInTheDocument();
    expect(screen.queryByText("Old words")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Proposed solution")).not.toBeInTheDocument();
    expect(screen.getByText(/Approved by Rakesh V/)).toBeInTheDocument();
    expect(screen.getByText("Due in 5 hours")).toBeInTheDocument();
    expect(buttons()).toEqual(["Send back"]);
  });

  it("says when priority work is late, and shows what's been built and what's stopped to ask", () => {
    api.items = [
      item({ id: "late", heading: "Late", stage: "ready", approved_solution: "A", approved_by: "Rakesh V", approved_at: "2026-11-02T10:00:00Z", due_at: new Date(Date.now() - 2 * 3_600_000).toISOString() }),
      item({ id: "asks", heading: "Asks", stage: "building", blocked_question: "This needs a setting changed. Should I?" }),
      item({ id: "built", heading: "Built", stage: "built", what_changed: "The filter now stays.", where_to_check: "Pipeline", branch: "feedback/x", commit_sha: "abcdef1234567" }),
    ];
    show("/feedback?tab=ready");
    expect(screen.getByText("2 hours late")).toBeInTheDocument();
    expect(screen.getByText("This needs a setting changed. Should I?")).toBeInTheDocument();
    expect(screen.getByText("The filter now stays.")).toBeInTheDocument();
    expect(screen.getByText("Built, waiting for deploy")).toBeInTheDocument();
    expect(screen.getByText("feedback/x · abcdef12")).toBeInTheDocument();
  });

  it("shows who else raised it, and what a duplicate is the same as", () => {
    api.items = [item({ also_raised_by: ["Ben Rep", "Cara Rep"] }), item({ id: "f2", stage: "duplicate", duplicate_of: { id: "f1", heading: "The filter forgets" } })];
    show();
    expect(screen.getByText("Also raised by Ben Rep, Cara Rep")).toBeInTheDocument();
    expect(screen.getByText("Same as: The filter forgets")).toBeInTheDocument();
  });

  describe("the AI read", () => {
    const SUGGESTED = { suggested_duplicate_of: { id: "main", heading: "The main task" }, suggested_duplicate_reason: "Both are the filter resetting." };

    it("shows a suggested duplicate, and a reviewer decides", async () => {
      api.items = [item(SUGGESTED)];
      show();
      expect(screen.getByText("The main task")).toBeInTheDocument();
      expect(screen.getByText("Both are the filter resetting.")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Yes, it's a duplicate" }));
      expect(api.duplicate.mock.calls[0][0]).toEqual({ feedbackId: "f1", data: { of: "main" } });
      await userEvent.click(screen.getByRole("button", { name: "No, keep it separate" }));
      expect(api.dismiss).toHaveBeenCalledWith({ feedbackId: "f1" });
    });

    it("someone who can only see gets the suggestion and no buttons", () => {
      api.summary = VIEWER;
      api.items = [item(SUGGESTED)];
      show();
      expect(screen.getByText("The main task")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Yes, it's a duplicate" })).not.toBeInTheDocument();
    });

    it("says what it has read, and a reviewer can ask again while the switch is on", async () => {
      api.summary = { ...REVIEWER, ai_read_on: true };
      api.items = [item({ ai_read_at: "2026-11-02T10:00:00Z" })];
      show();
      expect(screen.getByText(/Anything it filled in is a suggestion/)).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Read again" }));
      expect(api.readAgain).toHaveBeenCalledWith({ feedbackId: "f1" });
    });

    it("says nothing and offers nothing with the switch off and no read", () => {
      show();
      expect(screen.queryByText(/The AI/)).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Read again" })).not.toBeInTheDocument();
    });

    it("no Read again with the switch off, even after a read", () => {
      api.items = [item({ ai_read_at: "2026-11-02T10:00:00Z" })];
      show();
      expect(screen.getByText(/Anything it filled in is a suggestion/)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Read again" })).not.toBeInTheDocument();
    });
  });

  describe("comments", () => {
    const open = () => userEvent.click(screen.getByRole("button", { name: /Comment, or see the history/ }));

    it("posts what you write, and history reads as what happened", async () => {
      api.activity = [
        { id: "a1", kind: "stage", actor: "Sarthak A", from_stage: "review", to_stage: "roadmap", body: null, steers: false, created_at: "2026-11-02T10:00:00Z" },
        { id: "a2", kind: "comment", actor: "Rakesh V", from_stage: null, to_stage: null, body: "Keep it in the address.", steers: true, created_at: "2026-11-02T10:00:00Z" },
        { id: "a3", kind: "comment", actor: "Annie G", from_stage: null, to_stage: null, body: "Seen this too.", steers: false, created_at: "2026-11-02T10:00:00Z" },
      ];
      show();
      await open();
      expect(screen.getByText(/Sarthak A moved this to On the roadmap/)).toBeInTheDocument();
      expect(screen.getByText("Keep it in the address.")).toBeInTheDocument();
      expect(screen.getAllByText("Steers the work")).toHaveLength(1);
      await userEvent.type(screen.getByLabelText("Add a comment"), "A better way");
      await userEvent.click(screen.getByRole("button", { name: "Comment" }));
      expect(api.comment.mock.calls[0][0]).toEqual({ feedbackId: "f1", data: { body: "A better way" } });
    });

    it.each([
      [APPROVER, {}, "Your comment steers the work."],
      [REVIEWER, {}, "Your comment steers the work until it's approved."],
      [REVIEWER, { approved_at: "2026-11-02T10:00:00Z" }, "This is a note. It doesn't change the work."],
      [VIEWER, {}, "This is a note. It doesn't change the work."],
    ])("says whether your comment will count", async (access, fields, hint) => {
      api.summary = access;
      api.items = [item(fields)];
      show();
      await open();
      expect(screen.getByText(hint)).toBeInTheDocument();
    });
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
});
