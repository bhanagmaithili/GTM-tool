import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { RecordTasks } from "./RecordTasks";
import { TaskDetailSheet } from "./TaskDetailSheet";
import type { TaskActions } from "./useTaskActions";

const refetch = vi.fn();

vi.mock("@/shared/api/generated/tasks/tasks", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/tasks/tasks")>()),
  useGetTask: () => ({ isLoading: false, data: undefined, error: new ApiError(404, "Not Found", "That task doesn't exist, or it was deleted."), refetch }),
  useListRecordTasks: () => ({ isLoading: false, data: undefined, error: new ApiError(503, "Service Unavailable"), refetch }),
}));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => [fallback, () => undefined] }));

function wrap(children: ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{children}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("task panels when the server says no", () => {
  it("a link to a deleted task says so instead of loading forever", () => {
    wrap(<TaskDetailSheet taskId="gone" team={[]} actions={{} as TaskActions} onClose={() => undefined} onCall={() => undefined} onTouch={() => undefined} />);

    expect(screen.getByText("That task doesn't exist, or it was deleted.")).toBeInTheDocument();
  });

  it("a record's tasks that didn't load aren't shown as none", () => {
    wrap(<RecordTasks entityType="contact" entityId="p1" name="Ana" team={[]} meId="u1" canEdit />);

    expect(screen.queryByText("No tasks yet")).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Tasks didn't load");
  });
});
