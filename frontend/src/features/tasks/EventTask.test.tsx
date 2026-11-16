import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TaskItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { NewTaskDialog } from "./NewTaskDialog";
import { RecordPicker } from "./RecordPicker";
import { recordHref } from "./taskDue";
import { TaskRow } from "./TaskRow";
import type { TaskActions } from "./useTaskActions";

const state = vi.hoisted(() => ({ createTask: vi.fn(async (_task: unknown) => ({})) }));

vi.mock("@/shared/api/generated/events/events", () => ({
  useListCrmEvents: () => ({ data: { items: [{ id: "e1", name: "Example Summit", date_start: "2026-12-01" }, { id: "e2", name: "Other Forum", date_start: null }] } }),
}));
vi.mock("@/shared/api/generated/deals/deals", () => ({ useListDeals: () => ({ data: undefined }), useGetDealOptions: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useListProspects: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ useListAccounts: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({ useListPartnerAccounts: () => ({ data: undefined }) }));
vi.mock("@/shared/api/legacyWork", () => ({ createTask: state.createTask }));
vi.mock("./useTaskActions", () => ({ useRefreshTasks: () => () => undefined }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}><TooltipProvider><MemoryRouter>{node}</MemoryRouter></TooltipProvider></QueryClientProvider>);
beforeEach(() => state.createTask.mockClear());

describe("an event as the subject of a task", () => {
  it("the picker offers events only where asked, by name with the first day", async () => {
    wrap(<RecordPicker value={null} onChange={vi.fn()} types={["event"]} placeholder="Pick" />);
    await userEvent.click(screen.getByRole("button", { name: /Pick/ }));
    await userEvent.type(screen.getByLabelText("Search records"), "summ");
    expect(await screen.findByText("Example Summit")).toBeInTheDocument();
    expect(screen.getByText(/Dec 1, 2026/)).toBeInTheDocument();
    expect(screen.queryByText("Other Forum")).toBeNull();
  });

  it("the default picker does not list events (meetings use it)", async () => {
    wrap(<RecordPicker value={null} onChange={vi.fn()} placeholder="Pick" />);
    await userEvent.click(screen.getByRole("button", { name: /Pick/ }));
    await userEvent.type(screen.getByLabelText("Search records"), "summ");
    expect(screen.queryByText("Example Summit")).toBeNull();
  });

  it("the New task form sends entity_type event with the event's id", async () => {
    wrap(<NewTaskDialog onClose={vi.fn()} team={[{ id: "u1", name: "Sam" } as never]} meId="u1" />);
    await userEvent.type(screen.getByLabelText("What needs doing"), "Send the artwork");
    await userEvent.click(screen.getByRole("button", { name: /A prospect, deal, account or event/ }));
    await userEvent.type(screen.getByLabelText("Search records"), "summ");
    await userEvent.click(await screen.findByText("Example Summit"));
    fireEvent.click(screen.getByRole("button", { name: "Add task" }));
    await waitFor(() => expect(state.createTask).toHaveBeenCalled());
    expect((state.createTask.mock.calls[0] as unknown[] | undefined)?.[0]).toMatchObject({ entity_type: "event", entity_id: "e1", title: "Send the artwork", assigned_to_id: "u1" });
  });

  it("a task card shows the event's name and links to the event page", () => {
    const task = { id: "t1", title: "Send the artwork", status: "open", kind: "task", due_at: null, can_manage: true, can_delete: false, comment_count: 0, record: { type: "event", id: "e1", name: "Example Summit", subtitle: "Dec 1, 2026" } } as unknown as TaskItem;
    wrap(<TaskRow task={task} now={new Date("2026-11-16T10:00:00Z")} actions={{} as TaskActions} onOpen={vi.fn()} onCall={vi.fn()} onTouch={vi.fn()} />);
    const link = screen.getByRole("link", { name: /Example Summit/ });
    expect(link).toHaveAttribute("href", "/events/e1");
    expect(link).toHaveTextContent("Dec 1, 2026");
    expect(recordHref({ type: "event", id: "e1" })).toBe("/events/e1");
  });

  it("a card with no record (a removed event) still renders", () => {
    const task = { id: "t2", title: "Orphan", status: "open", kind: "task", due_at: null, can_manage: true, can_delete: false, comment_count: 0, record: null } as unknown as TaskItem;
    wrap(<TaskRow task={task} now={new Date()} actions={{} as TaskActions} onOpen={vi.fn()} onCall={vi.fn()} onTouch={vi.fn()} />);
    expect(screen.getByText("Orphan")).toBeInTheDocument();
  });
});
