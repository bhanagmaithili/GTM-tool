import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentSequenceItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { MemoryRouter } from "react-router-dom";
import { SequencesPage } from "./SequencesPage";

const api = vi.hoisted(() => ({ create: vi.fn(), opened: vi.fn(), list: { data: [] as unknown[], isLoading: false, error: null as unknown }, settings: { data: { runner_on: false, agent_on: false, agent_ready: false, author_reviews_on: false } }, me: { data: { is_admin: false } }, put: vi.fn(), putDays: vi.fn(), runs: [] as unknown[], load: [] as unknown[] }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentSequences: () => api.list,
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

const SEQ = { id: "s1", name: "Weekly LinkedIn post", channel: "LinkedIn company page", program: null, piece_kind: "post", rhythm: "weekly", interval_days: null, start_date: "2026-11-16", status: "approved", owner: { id: "u1", name: "Harika" }, approver: { id: "u2", name: "Raghav" }, approved_at: null, steps: 4, next_due: "2026-11-23", last_run: "2026-11-16", can_edit: true, can_submit: false, can_approve: false } as ContentSequenceItem;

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
    api.list.data = [];
    show();
    expect(screen.getByText("No sequences yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /New sequence/ }));
    expect(screen.getByText("Start sequence")).toBeInTheDocument();
  });

  it("lists a sequence with its status, rhythm, steps and next period; the runner switch is for admins only", () => {
    api.list.data = [SEQ];
    show();
    expect(screen.getByText("Weekly LinkedIn post")).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText(/Every week · 4 steps · next/)).toBeInTheDocument();
    expect(screen.queryByText("Daily runner")).toBeNull();
  });

  it("shows an admin the daily runner switch, off", () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    show();
    expect(screen.getByText("Daily runner")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Daily runner" })).not.toBeChecked();
  });

  it("shows an admin the Agent drafting switch, off, and says the Studio slots are not on yet", async () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    show();
    expect(screen.getByRole("switch", { name: "Agent drafting" })).not.toBeChecked();
    expect(screen.getByText(/slots .* are not both on yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Agent drafting" }));
    expect(api.put).toHaveBeenCalledWith({ data: { agent_on: true } });
  });

  it("shows an admin the Author reads the agent's page draft first switch, off, and saves only that key", async () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    show();
    expect(screen.getByRole("switch", { name: "Author reads the agent's page draft first" })).not.toBeChecked();
    await userEvent.click(screen.getByRole("switch", { name: "Author reads the agent's page draft first" }));
    expect(api.put).toHaveBeenCalledWith({ data: { author_reviews_on: true } });
  });

  it("shows an admin the Readable drafts switch, off; turning it on asks first, then saves only that key; non-admins do not see it", async () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    api.put.mockClear();
    show();
    expect(screen.getByText("Readable drafts")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Readable drafts" })).not.toBeChecked();
    await userEvent.click(screen.getByRole("switch", { name: "Readable drafts" }));
    expect(screen.getByText("Turn on readable drafts?")).toBeInTheDocument();
    expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("switch", { name: "Readable drafts" }));
    await userEvent.click(screen.getByRole("button", { name: "Turn it on" }));
    expect(api.put).toHaveBeenCalledWith({ data: { readable_drafts_on: true } });
  });

  it("turns Readable drafts off without asking", async () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    api.put.mockClear();
    api.settings.data = { ...api.settings.data, readable_drafts_on: true } as typeof api.settings.data;
    show();
    await userEvent.click(screen.getByRole("switch", { name: "Readable drafts" }));
    expect(api.put).toHaveBeenCalledWith({ data: { readable_drafts_on: false } });
    api.settings.data = { ...api.settings.data, readable_drafts_on: false } as typeof api.settings.data;
  });

  it("does not show a non-admin the Readable drafts switch", () => {
    api.me.data = { is_admin: false };
    api.list.data = [SEQ];
    show();
    expect(screen.queryByText("Readable drafts")).not.toBeInTheDocument();
  });

  it("lets an admin change the Measure days for a kind and saves only what changed; non-admins do not see it", async () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    show();
    expect(screen.getByText("Measure task: days after posting")).toBeInTheDocument();
    const post = screen.getByLabelText("Post");
    await userEvent.clear(post);
    await userEvent.type(post, "3");
    await userEvent.click(screen.getByRole("button", { name: "Save days" }));
    expect(api.putDays).toHaveBeenCalledWith({ data: { days: { post: 3 } } });
  });

  it("hides the Measure days from people who are not admins", () => {
    api.me.data = { is_admin: false };
    api.list.data = [SEQ];
    show();
    expect(screen.queryByText("Measure task: days after posting")).toBeNull();
  });

  it("lists the runs in progress with the step each is at and says when one is late", async () => {
    api.list.data = [SEQ];
    api.runs = [{ run_id: "r1", sequence_id: "s1", sequence_name: "Company post", period_start: "2026-11-16", step_position: 2, step_total: 4, step_kind: "review", step_label: null, due_on: "2026-11-17", overdue: true, days_late: 2, owner: { id: "u1", name: "Harika" }, channel: "LinkedIn posts", piece_status: "draft" }];
    api.load = [{ program: "Be found", channel: "LinkedIn posts", sequences: 1, due_items: 2, overdue_items: 1, runs_in_progress: 1 }];
    show();
    expect(screen.getByText("Step 2 of 4")).toBeInTheDocument();
    expect(screen.getByText("2 days late")).toBeInTheDocument();
    expect(screen.getByText(/LinkedIn posts: 2 due, 1 late/)).toBeInTheDocument();
    api.runs = [];
    api.load = [];
  });

  it("after a template draft is made, refetches the list and then opens the drawer with the id the server answered with", async () => {
    api.list.data = [];
    api.create.mockResolvedValue({ id: "s77", piece_kind: "page", channel: "Pillar pages" });
    const client = new QueryClient();
    const refetch = vi.spyOn(client, "refetchQueries");
    show(client);
    await userEvent.click(screen.getByRole("button", { name: /New from template/ }));
    await userEvent.click(screen.getByRole("button", { name: /Pillar pages/ }));
    await userEvent.click(screen.getByRole("button", { name: "Make the draft" }));
    await vi.waitFor(() => expect(api.opened).toHaveBeenCalledWith("s77"));
    expect(refetch).toHaveBeenCalledWith({ queryKey: ["list"] });
  });
});
