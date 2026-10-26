import { render, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import TasksPage from "./Tasks";

const api = vi.hoisted(() => ({ workspace: vi.fn() }));
vi.mock("../lib/api", () => ({
  tasksApi: { workspace: api.workspace },
  sequencesApi: { list: () => Promise.resolve([]) },
  globalSearchApi: { search: () => Promise.resolve({ sections: [] }) },
}));
vi.mock("../lib/AuthContext", () => ({ useAuth: () => ({ user: { id: "me", role: "admin", name: "Me" } }) }));
vi.mock("../lib/ToastContext", () => ({ useToast: () => ({ error: vi.fn(), success: vi.fn(), info: vi.fn() }) }));
vi.mock("../components/CadenceStepAction", () => ({
  default: ({ task }: { task: { id: string } }) => <button type="button">Advance step {task.id}</button>,
}));

const baseTask = {
  entity_type: "contact" as const,
  entity_id: "c1",
  entity_name: "Jane Doe",
  entity_link: "/account-sourcing/contacts/c1",
  task_type: "manual" as const,
  status: "open" as const,
  priority: "medium" as const,
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
  comments: [],
};

const lastWorkspaceParams = () => api.workspace.mock.calls[api.workspace.mock.calls.length - 1][0];

function setViewport(compact: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: compact && query.includes("1080"),
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

describe("Tasks on a phone or tablet", () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    api.workspace.mockReset().mockResolvedValue({
      items: [
        { ...baseTask, id: "mine", title: "Call Jane", assigned_to_id: "me" },
        { ...baseTask, id: "theirs", title: "Teammate task", assigned_to_id: "other" },
        { ...baseTask, id: "step", title: "Sequence call", assigned_to_id: "me", source: "cadence", step_type: "call", contact_id: "c1" },
      ],
      closedTotal: 0,
    });
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("lists only my tasks, ignoring the hidden desktop filters", async () => {
    setViewport(true);
    render(
      <MemoryRouter initialEntries={["/tasks?scope=team&entity=deal&deal=d1&view=sequences"]}>
        <TasksPage />
      </MemoryRouter>,
    );
    await waitFor(() => expect(api.workspace).toHaveBeenCalled());
    const params = lastWorkspaceParams();
    expect(params).toMatchObject({ scope: "mine", entityType: undefined, dealId: undefined });

    const list = document.querySelector(".tasks-mobile-list") as HTMLElement;
    await waitFor(() => expect(within(list).getByText("Call Jane")).toBeInTheDocument());
    expect(within(list).queryByText("Teammate task")).not.toBeInTheDocument();
  });

  it("lets a sequence step be advanced from the compact list", async () => {
    setViewport(true);
    render(
      <MemoryRouter initialEntries={["/tasks?view=sequences"]}>
        <TasksPage />
      </MemoryRouter>,
    );
    const list = await waitFor(() => document.querySelector(".tasks-mobile-list") as HTMLElement);
    // jsdom doesn't evaluate the ≤1080 px media query, so the compact list is
    // display:none here — query it with hidden: true.
    expect(await within(list).findByRole("button", { name: "Advance step step", hidden: true })).toBeInTheDocument();
  });

  it("keeps the desktop queue filters on wide screens", async () => {
    setViewport(false);
    render(
      <MemoryRouter initialEntries={["/tasks?scope=team&entity=deal"]}>
        <TasksPage />
      </MemoryRouter>,
    );
    await waitFor(() => expect(api.workspace).toHaveBeenCalled());
    expect(lastWorkspaceParams()).toMatchObject({ scope: "team", entityType: "deal" });
  });
});

describe("Tasks closed history paging", () => {
  const originalMatchMedia = window.matchMedia;
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("loads the next page of closed tasks when the server has more", async () => {
    setViewport(false);
    const done = (id: string, title: string) => ({ ...baseTask, id, title, status: "completed" as const, assigned_to_id: "me" });
    api.workspace
      .mockReset()
      .mockResolvedValueOnce({ items: [done("c1", "Newest done"), done("c2", "Second done")], closedTotal: 3 })
      .mockResolvedValueOnce({ items: [done("c3", "Oldest done")], closedTotal: 3 });

    const { findByRole, findByText, queryByRole } = render(
      <MemoryRouter initialEntries={["/tasks?status=completed"]}>
        <TasksPage />
      </MemoryRouter>,
    );

    expect(await findByText(/latest 2 of 3 closed tasks/)).toBeInTheDocument();
    (await findByRole("button", { name: "Load older" })).click();

    await waitFor(() => expect(lastWorkspaceParams()).toMatchObject({ closedOffset: 2 }));
    expect(await findByText("Oldest done")).toBeInTheDocument();
    await waitFor(() => expect(queryByRole("button", { name: "Load older" })).not.toBeInTheDocument());
  });
});
