import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { EventTasks } from "./EventTasks";

const row = { id: "t1", title: "Send the artwork", status: "open", kind: "task", priority: "medium", due_at: "2026-11-20T09:00:00Z", completed_at: null, can_manage: true, can_delete: false, comment_count: 0, assignee: { id: "u1", name: "Sam" }, record: { type: "event", id: "e1", name: "Example Summit", subtitle: null } };
const seen = vi.hoisted(() => ({ params: null as unknown }));
vi.mock("@/shared/api/generated/tasks/tasks", async (load) => ({
  ...(await load<object>()),
  useListRecordTasks: (params: unknown) => { seen.params = params; return { isLoading: false, error: null, data: [row], refetch: vi.fn() }; },
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Sam" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1" } }) }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_k: string, fallback: T) => [fallback, () => undefined] }));
vi.mock("@/shared/api/generated/events/events", () => ({ useListCrmEvents: () => ({ data: { items: [] } }) }));

const show = (canEdit: boolean) => render(<QueryClientProvider client={new QueryClient()}><TooltipProvider><MemoryRouter><EventTasks eventId="e1" name="Example Summit" canEdit={canEdit} /></MemoryRouter></TooltipProvider></QueryClientProvider>);

describe("the event's Tasks section", () => {
  it("lists the event's tasks and offers a New task for the event to people who can edit", async () => {
    show(true);
    expect(seen.params).toEqual({ entity_type: "event", entity_id: "e1" });
    expect(screen.getByText("Send the artwork")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Details/ }));
    expect(screen.getByRole("dialog", { name: "New task" })).toBeInTheDocument();
    expect(screen.queryByText("About")).toBeNull(); // the event is already chosen
  });

  it("hides adding for people who cannot edit the event", () => {
    show(false);
    expect(screen.getByText("Send the artwork")).toBeInTheDocument();
    expect(screen.queryByLabelText("New task")).toBeNull();
    expect(screen.queryByRole("button", { name: /Details/ })).toBeNull();
  });
});
