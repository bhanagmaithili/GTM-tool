import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentRunItem } from "@/shared/api/generated/model";
import { RunCard } from "./RunCard";

const api = vi.hoisted(() => ({ draft: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useChangeContentRun: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDraftContentRunNow: () => ({ mutateAsync: api.draft, isPending: false }),
  useRedraftContentRun: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

const RUN = { id: "r1", period_start: "2026-11-16", theme: "Encore", notes: null, references: null, piece_id: "p1", piece_status: "draft", open_steps: 1, agent_state: "failed", agent_message: "The agent couldn't draft this period (Studio timed out). A Draft task was made for a person instead.", agent_piece_ids: [], created_at: "2026-11-16" } as ContentRunItem;
const show = (props: object) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RunCard onSaved={vi.fn()} run={RUN} {...props} />
    </QueryClientProvider>,
  );

describe("RunCard agent step", () => {
  it("says what the agent did and offers Draft it now to someone who may start it", async () => {
    show({ hasAgent: true, canStart: true });
    expect(screen.getByText("Agent failed")).toBeInTheDocument();
    expect(screen.getByText(/Studio timed out/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Draft it now" }));
    expect(api.draft).toHaveBeenCalledWith({ runId: "r1" });
  });

  it("shows nothing about an agent when the sequence has none, and no button when you may not start it", () => {
    show({ hasAgent: false, canStart: true });
    expect(screen.queryByText("Agent failed")).toBeNull();
    expect(screen.queryByRole("button", { name: "Draft it now" })).toBeNull();
  });

  it("shows the one Needs attention state with Studio's reason and still offers Draft it now to a person", async () => {
    show({ hasAgent: true, canStart: true, run: { ...RUN, agent_state: "needs_attention", agent_message: "Needs attention: Studio's answer was cut off. Nothing was retried or spent." } });
    expect(screen.getByText("Needs attention")).toBeInTheDocument();
    expect(screen.getByText(/was cut off/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Draft it now" }));
    expect(api.draft).toHaveBeenCalled();
  });

  it("hides the button once the agent has drafted", () => {
    show({ hasAgent: true, canStart: true, run: { ...RUN, agent_state: "drafted" } });
    expect(screen.queryByRole("button", { name: "Draft it now" })).toBeNull();
  });
});
