import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Card } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { Conversation } from "./Conversation";

const applyCard = vi.hoisted(() => vi.fn());
const decideZippyAction = vi.hoisted(() => vi.fn());
vi.mock("./apply", () => ({ applyCard, touched: () => [] }));
vi.mock("@/shared/api/generated/assistant/assistant", () => ({ decideZippyAction, getGetZippyThreadQueryKey: (id: string) => [`/api/v2/assistant/threads/${id}`] }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const CARD: Card = { id: "c1", kind: "task", title: "Call Priya back", lines: ["On Acme"], payload: { title: "Call Priya back" }, status: "pending" };

function show(live: boolean) {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <Conversation
          threadId="t1"
          messages={
            live
              ? []
              : [{ id: "m1", role: "zippy", text: "Here's a task.", steps: [], cards: [CARD], records: {}, status: "ok", cost_usd: 0.001, created_at: "2026-10-28T10:00:00Z" }]
          }
          live={live ? { question: "Remind me", playbook: null, text: "Here's a task", steps: [], doing: null, cards: [CARD], error: null } : null}
        />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Zippy's cards", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    Element.prototype.scrollIntoView = vi.fn();
    applyCard.mockResolvedValue(undefined);
    decideZippyAction.mockResolvedValue(undefined);
  });

  it("can't be applied while the answer is still being written: the card isn't saved yet, so its decision would be lost", async () => {
    show(true);

    const apply = screen.getByRole("button", { name: /Create task/ });
    expect(apply).toBeDisabled();
    expect(screen.getByRole("button", { name: /Dismiss/ })).toBeDisabled();
    await userEvent.click(apply);
    expect(applyCard).not.toHaveBeenCalled();
  });

  it("applies once the answer is stored, and records the decision", async () => {
    show(false);

    await userEvent.click(screen.getByRole("button", { name: /Create task/ }));

    expect(applyCard).toHaveBeenCalledTimes(1);
    expect(decideZippyAction).toHaveBeenCalledWith("c1", { status: "applied", error: null, result: null });
    expect(screen.getByText("Applied")).toBeInTheDocument();
  });
});
