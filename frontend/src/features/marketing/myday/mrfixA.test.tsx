import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TaskActions } from "@/features/tasks/useTaskActions";
import { rowLabel } from "../reviewLoad";
import { CLOSE_ANYWAY, DecideBlock, withDecisionGuard, type DecisionView } from "./DecideBlock";
import { MyDayRow } from "./MyDayRow";
import { MyDayTiles } from "./MyDayTiles";
import { isOlder, OlderFold } from "./OlderFold";
import { plainDetails } from "./plainDetails";
import type { MyDayItem } from "./types";

const api = vi.hoisted(() => ({ apiFetch: vi.fn() }));
const complete = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<typeof import("@/shared/api/http")>()), apiFetch: api.apiFetch }));
vi.mock("@/shared/api/generated/my-day/my-day", () => ({ useGetPickup: () => ({ data: { waiting: 2, overdue: 0 }, isLoading: false, error: null }) }));
vi.mock("@/features/tasks/useTaskActions", () => ({ useTaskActions: () => ({ complete }) }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const item = (over: Partial<MyDayItem> = {}): MyDayItem => ({ key: "task:1", source_kind: "task", source_id: "1", title: "Approve the 8 content sequences", owner_id: null, owner_name: "Asha", due_on: "2026-11-01", group: "overdue", tag: "task", tag_label: "Task", event_name: null, status: "open", open_as: "task", open_id: "1", task_id: "1", ...over });
const ASK: DecisionView = { is_decision: true, question: "Name HighRadius?", options: ["Name them", "Do not name them"], place_url: "/marketing/permissions", place_label: "Customer permissions", decided: null };

beforeEach(() => { api.apiFetch.mockReset(); complete.mockReset(); });

describe("My day rows and tiles", () => {
  it("shows the reason under the title and opens the sequences page for the sequences item", () => {
    wrap(<ul><MyDayRow item={item({ reason: "Drafting starts only after this. Waiting since 18 Nov.", link: "/marketing/sequences" })} /></ul>);
    expect(screen.getByText("Drafting starts only after this. Waiting since 18 Nov.")).toBeInTheDocument();
    expect(screen.getByRole("link")).toHaveAttribute("href", "/marketing/sequences");
  });
  it("the approval tile is the server's count and opens the To approve tab", () => {
    wrap(<MyDayTiles open={4} approve={3} />);
    const tile = screen.getByRole("link", { name: /Waiting for your approval/ });
    expect(tile).toHaveTextContent("3");
    expect(tile).toHaveAttribute("href", "/marketing/review-send?scope=approving");
  });
  it("the Review load names the channel only", () => {
    expect(rowLabel({ program: "be-found", channel: "Pillar pages", expected_runs: 1, in_review: 1, in_review_mine: 1 })).toBe("Pillar pages");
  });
  it("hides the internal Details lines", () => {
    expect(plainDetails("Type: task\nOwner (from the backlog): Asha\nSource: D1 7.2 item 3\nFour facts exist.")).toBe("Four facts exist.");
  });
});

describe("Older than a week", () => {
  it("folds only tasks overdue by more than 7 days into one line with a Close each", () => {
    expect(isOlder(item({ due_on: "2026-11-10" }), "2026-11-18")).toBe(true);
    expect(isOlder(item({ due_on: "2026-11-11" }), "2026-11-18")).toBe(false);
    expect(isOlder(item({ due_on: "2026-11-01", source_kind: "review_piece", task_id: null }), "2026-11-18")).toBe(false);
    wrap(<ul><OlderFold rows={[item(), item({ key: "task:2", task_id: "2", title: "B" })]} /></ul>);
    fireEvent.click(screen.getByText(/Older than a week: 2 tasks, most look finished. Review and close./));
    fireEvent.click(screen.getAllByRole("button", { name: "Close" })[1]);
    expect(complete).toHaveBeenCalledWith("2");
  });
});

describe("Decide block", () => {
  it("records the chosen option with the note", async () => {
    api.apiFetch.mockImplementation((_url: string, opts?: RequestInit) => Promise.resolve(opts?.method === "POST" ? { ...ASK, decided: { option: "Do not name them", note: "No consent", by_name: "Asha", at: "x" } } : ASK));
    wrap(<DecideBlock taskId="t1" />);
    const record = await screen.findByRole("button", { name: "Record decision" });
    expect(record).toBeDisabled();
    fireEvent.click(screen.getByLabelText("Do not name them"));
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "No consent" } });
    fireEvent.click(record);
    await waitFor(() => expect(api.apiFetch).toHaveBeenCalledWith("/api/v2/marketing/my-day/tasks/t1/decision", { method: "POST", body: JSON.stringify({ option: "Do not name them", note: "No consent" }) }));
    expect(await screen.findByText(/Decided:/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Customer permissions" })).toHaveAttribute("href", "/marketing/permissions");
  });
  it("shows nothing for a task that is not a decision, and a plain line for one with no payload", async () => {
    api.apiFetch.mockResolvedValue({ ...ASK, is_decision: false });
    const first = wrap(<DecideBlock taskId="a" />);
    await waitFor(() => expect(api.apiFetch).toHaveBeenCalled());
    expect(first.container).toBeEmptyDOMElement();
    first.unmount();
    api.apiFetch.mockResolvedValue({ ...ASK, options: [], question: null, place_url: null });
    wrap(<DecideBlock taskId="b" />);
    expect(await screen.findByText(/No decision is recorded on this task/)).toBeInTheDocument();
  });
  it("Mark done on a decision with no decision asks first; a normal task does not", async () => {
    const actions = { complete: vi.fn().mockResolvedValue(true) } as unknown as TaskActions;
    const confirm = vi.fn().mockReturnValue(false);
    api.apiFetch.mockResolvedValue({ ...ASK, options: [] });
    expect(await withDecisionGuard(actions, confirm).complete("t1")).toBe(false);
    expect(confirm).toHaveBeenCalledWith(CLOSE_ANYWAY);
    expect(actions.complete).not.toHaveBeenCalled();
    confirm.mockReturnValue(true);
    await withDecisionGuard(actions, confirm).complete("t1");
    expect(actions.complete).toHaveBeenCalledWith("t1");
    api.apiFetch.mockResolvedValue({ ...ASK, is_decision: false });
    confirm.mockClear();
    await withDecisionGuard(actions, confirm).complete("t2");
    expect(confirm).not.toHaveBeenCalled();
  });
});
