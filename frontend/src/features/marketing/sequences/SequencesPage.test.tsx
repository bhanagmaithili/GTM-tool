import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { MemoryRouter } from "react-router-dom";
import { SequencesPage } from "./SequencesPage";

const api = vi.hoisted(() => ({ create: vi.fn(), opened: vi.fn(), list: { data: [] as unknown[], isLoading: false, error: null as unknown }, rows: { data: undefined as unknown, isLoading: false, error: null as unknown, refetch: vi.fn() }, pause: vi.fn(), settings: { data: { runner_on: false, agent_on: false, agent_ready: false, author_reviews_on: false } }, me: { data: { is_admin: false } }, put: vi.fn(), putDays: vi.fn(), runs: [] as unknown[], load: [] as unknown[] }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentSequences: () => api.list,
  useListSequenceRows: () => api.rows,
  getListSequenceRowsQueryKey: () => ["rows"],
  usePauseContentSequence: () => ({ mutateAsync: api.pause, isPending: false }),
  useGetContentSequenceSettings: () => api.settings,
  getGetContentSequenceSettingsQueryKey: () => ["settings"],
  getGetContentSequenceQueryKey: () => ["one"],
  getListContentSequencesQueryKey: () => ["list"],
  usePutContentSequenceSettings: () => ({ mutateAsync: api.put, isPending: false }),
  useCreateContentSequence: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGetContentSequence: (id: string) => {
    api.opened(id);
    return { data: undefined, isLoading: true, error: null };
  },
  useListRunsInProgress: () => ({ data: api.runs }),
  useListContentLoadByChannel: () => ({ data: api.load }),
  useGetMeasureDays: () => ({ data: { kinds: [{ kind: "post", label: "Post", days: 7, default_days: 7, changed: false }, { kind: "article", label: "Article", days: 10, default_days: 14, changed: true }] } }),
  usePutMeasureDays: () => ({ mutateAsync: api.putDays, isPending: false }),
  getGetMeasureDaysQueryKey: () => ["measure-days"],
}));
vi.mock("./templateApi", () => ({
  useContentTemplates: () => ({ data: [{ key: "pillar_pages", title: "Pillar pages", channel: "Pillar pages", piece_kind: "page", rhythm: "custom", interval_days: 14, note: null, approver_ready: true, steps: [], plan_channels: [] }], isLoading: false }),
  useCreateFromTemplate: () => ({ mutateAsync: api.create, isPending: false }),
}));
vi.mock("@/shared/api/generated/tasks/tasks", () => ({ useListPrograms: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => api.me }));

const BASE = { channel: "Pillar pages", piece_kind: "page", owner: { id: "u1", name: "Harika Manukonda" }, period_start: "2026-11-18", how_often: "1 per week", how_often_from_channel: true, next_piece: "2026-11-25", approvals: { people: ["Vinay Appalla", "Raghav Kumar"], source: "approval_settings", note: null }, step_position: 1, step_total: 3, step_label: "Choose the theme", steps: [{ position: 1, label: "Choose the theme", state: "current" }, { position: 2, label: "Draft", state: "todo" }, { position: 3, label: "Approve", state: "todo" }], days_late: 0, can_edit: true, is_test: false, can_take_action: true };
const LATE = { ...BASE, id: "s1", name: "Newsletter", state: "late", group: "needs_person", headline: "3 days late.", sentence: "Waiting for a theme. Harika picks one; the agent then drafts.", action: { target: "task", task_id: "t-9" } };
const REVIEW = { ...BASE, id: "s2", name: "Case studies", state: "waiting", group: "needs_person", headline: "In review 2 days.", sentence: "Raghav to approve.", can_take_action: false, action: { target: "piece", piece_id: "p-4", focus: "approve" } };
const TRACK = { ...BASE, id: "s3", name: "Blog articles", state: "on_track", group: "on_track", headline: "On track.", sentence: "Approved and packaged, waiting to be posted by 24 Nov.", can_take_action: false, action: { target: "piece", piece_id: "p-5", focus: "publish" } };
const DRAFT = { ...BASE, id: "s4", name: "TEST-VERIFY", state: "draft", group: "hidden", headline: "Not running.", sentence: "Draft sequence.", action: null, is_test: true };
const rows = (list: unknown[], hidden = 0) => ({ rows: list, late: list.filter((r) => (r as { state: string }).state === "late").length, waiting: 1, on_track: 1, hidden });

function show(client = new QueryClient()) {
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <TooltipProvider>
          <SequencesPage />
        </TooltipProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("Marketing Sequences", () => {
  it("says so when there are none and offers a new one", async () => {
    api.rows.data = rows([]);
    show();
    expect(screen.getByText("No sequences yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /New sequence/ }));
    expect(screen.getByText("Start sequence")).toBeInTheDocument();
  });

  it("groups the rows into Needs a person first and On track, with the chip counts and the draft and test ones hidden", () => {
    api.rows.data = rows([LATE, REVIEW, TRACK, DRAFT], 1);
    show();
    expect(screen.getByRole("heading", { name: "Needs a person" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "On track" })).toBeInTheDocument();
    expect(screen.getByText("1 late")).toBeInTheDocument();
    expect(screen.queryByText("TEST-VERIFY")).toBeNull();
    expect(screen.getByText(/1 draft and test sequence is hidden/)).toBeInTheDocument();
    expect(screen.getByText("3 days late.")).toBeInTheDocument();
    expect(screen.getAllByText("Vinay Appalla, then Raghav Kumar", { selector: "p" }).length).toBe(3);
  });

  it("Take action opens the exact task or piece, others see View the piece, and every row has a visible Edit", () => {
    api.rows.data = rows([LATE, REVIEW, TRACK]);
    show();
    expect(screen.getByRole("link", { name: "Take action" })).toHaveAttribute("href", "/marketing/my-day?task=t-9");
    expect(screen.getAllByRole("link", { name: "View the piece" })[0]).toHaveAttribute("href", "/marketing/review-send?piece=p-4&focus=approve");
    expect(screen.getAllByRole("link", { name: "View the piece" })[1]).toHaveAttribute("href", "/marketing/review-send?piece=p-5&focus=publish");
    expect(screen.getAllByRole("button", { name: /^Edit / })).toHaveLength(3);
  });

  it("All steps opens the step list; Pause asks first and then pauses that sequence", async () => {
    api.rows.data = rows([LATE]);
    api.pause.mockClear();
    show();
    await userEvent.click(screen.getByRole("button", { name: "All steps" }));
    expect(screen.getByText(/2 · Draft/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(screen.getByText(/No new pieces are made until you resume/)).toBeInTheDocument();
    expect(api.pause).not.toHaveBeenCalled();
    await userEvent.click(screen.getAllByRole("button", { name: "Pause" })[0]);
    expect(api.pause).toHaveBeenCalledWith({ sequenceId: "s1" });
  });

  it("shows a retry instead of a blank page when the sequences cannot be loaded", async () => {
    api.rows.data = undefined;
    api.rows.error = new Error("x");
    show();
    expect(screen.getByText("Could not load the sequences")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(api.rows.refetch).toHaveBeenCalled();
    api.rows.error = null;
  });

  it("after a template draft is made, refetches the list and then opens the drawer with the id the server answered with", async () => {
    api.rows.data = rows([]);
    api.create.mockResolvedValue({ id: "s77", piece_kind: "page", channel: "Pillar pages" });
    const client = new QueryClient();
    const refetch = vi.spyOn(client, "refetchQueries");
    show(client);
    await userEvent.click(screen.getByRole("button", { name: /New from template/ }));
    await userEvent.click(screen.getByRole("button", { name: /Pillar pages/ }));
    await userEvent.click(screen.getByRole("button", { name: "Make the draft" }));
    await vi.waitFor(() => expect(api.opened).toHaveBeenCalledWith("s77"));
    expect(refetch).toHaveBeenCalledWith({ queryKey: ["rows"] });
  });
});

describe("Sequences settings tab", () => {
  const settingsTab = async () => {
    api.rows.data = rows([TRACK]);
    show();
    await userEvent.click(screen.getByRole("tab", { name: "Settings" }));
  };

  it("says what is happening now on each line and lets an admin switch the runner and the agent, saving only that key", async () => {
    api.me.data = { is_admin: true };
    api.put.mockClear();
    await settingsTab();
    expect(screen.getByText(/Off now: nothing is made when a period starts/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Create each period's piece automatically" }));
    expect(api.put).toHaveBeenCalledWith({ data: { runner_on: true } });
    await userEvent.click(screen.getByRole("switch", { name: "Let the agent write first drafts" }));
    expect(api.put).toHaveBeenCalledWith({ data: { agent_on: true } });
  });

  it("Readable drafts asks before turning on and then saves only that key; a non-admin only reads the state", async () => {
    api.me.data = { is_admin: true };
    api.put.mockClear();
    await settingsTab();
    await userEvent.click(screen.getByRole("switch", { name: "Readable drafts" }));
    expect(screen.getByText("Turn on readable drafts?")).toBeInTheDocument();
    expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Turn it on" }));
    expect(api.put).toHaveBeenCalledWith({ data: { readable_drafts_on: true } });
  });

  it("does not let a non-admin change a switch or see the Measure days", async () => {
    api.me.data = { is_admin: false };
    await settingsTab();
    expect(screen.getByRole("switch", { name: "Let the agent write first drafts" })).toBeDisabled();
    expect(screen.queryByText("Measure task: days after posting")).toBeNull();
    expect(screen.getByText(/Readable drafts: Off now/)).toBeInTheDocument();
  });

  it("lets an admin change the Measure days for a kind and saves only what changed", async () => {
    api.me.data = { is_admin: true };
    await settingsTab();
    const post = screen.getByLabelText("Post");
    await userEvent.clear(post);
    await userEvent.type(post, "3");
    await userEvent.click(screen.getByRole("button", { name: "Save days" }));
    expect(api.putDays).toHaveBeenCalledWith({ data: { days: { post: 3 } } });
  });

  it("Show draft and test sequences is a view setting that lists them when on", async () => {
    api.me.data = { is_admin: false };
    api.rows.data = rows([TRACK, DRAFT], 1);
    show();
    await userEvent.click(screen.getByRole("tab", { name: "Settings" }));
    expect(screen.getByText(/Off now: 1 hidden/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Show draft and test sequences" }));
    await userEvent.click(screen.getByRole("tab", { name: "Sequences" }));
    expect(screen.getByText("TEST-VERIFY")).toBeInTheDocument();
  });
});
