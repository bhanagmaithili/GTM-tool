import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import TaskCenterModal from "./TaskCenterModal";

const api = vi.hoisted(() => ({
  listDetailed: vi.fn(),
  create: vi.fn(),
}));
vi.mock("../../lib/api", () => ({ tasksApi: api }));
vi.mock("../../lib/cachedFetch", () => ({ getCachedUsers: () => Promise.resolve([]) }));
vi.mock("../../lib/AuthContext", () => ({ useAuth: () => ({ user: { id: "me", role: "sdr" } }) }));

let entitySeq = 0;
function renderInline() {
  // A fresh entity per test keeps the module-level task cache out of the way.
  entitySeq += 1;
  return render(<TaskCenterModal mode="inline" entityType="deal" entityId={`deal-${entitySeq}`} entityLabel="Acme" />);
}

describe("TaskCenterModal", () => {
  beforeEach(() => {
    api.listDetailed.mockReset().mockResolvedValue({ items: [], refreshMode: "none" });
    api.create.mockReset();
  });

  it("creates one task on a double click and sends the due time as an instant", async () => {
    let resolveCreate: () => void = () => {};
    api.create.mockImplementation(() => new Promise<void>((resolve) => { resolveCreate = resolve; }));
    renderInline();
    fireEvent.click(await screen.findByRole("button", { name: /Manual task/ }));
    fireEvent.change(screen.getByPlaceholderText("Title"), { target: { value: "Send pricing" } });
    const due = document.querySelector('input[type="datetime-local"]') as HTMLInputElement;
    fireEvent.change(due, { target: { value: "2026-10-20T14:00" } });

    const save = screen.getByRole("button", { name: "Save task" });
    fireEvent.click(save);
    fireEvent.click(save);
    expect(api.create).toHaveBeenCalledTimes(1);
    expect(api.create.mock.calls[0][0].due_at).toBe(new Date("2026-10-20T14:00").toISOString());
    resolveCreate();
    await waitFor(() => expect(screen.queryByPlaceholderText("Title")).not.toBeInTheDocument());
  });

  it("shows a failed save instead of swallowing it", async () => {
    api.create.mockRejectedValue(new Error("Entity not visible"));
    renderInline();
    fireEvent.click(await screen.findByRole("button", { name: /Manual task/ }));
    fireEvent.change(screen.getByPlaceholderText("Title"), { target: { value: "Send pricing" } });
    fireEvent.click(screen.getByRole("button", { name: "Save task" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save the task: Entity not visible");
  });

  it("shows a load failure with Retry instead of an empty task list", async () => {
    api.listDetailed.mockRejectedValueOnce(new Error("Server error"));
    renderInline();
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load tasks: Server error");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByText(/No open manual tasks/)).toBeInTheDocument());
  });
});
