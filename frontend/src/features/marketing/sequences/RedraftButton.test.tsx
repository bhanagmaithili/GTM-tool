import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentRunItem } from "@/shared/api/generated/model";
import { RunCard } from "./RunCard";

const api = vi.hoisted(() => ({ redraft: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useChangeContentRun: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDraftContentRunNow: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRedraftContentRun: () => ({ mutateAsync: api.redraft, isPending: false }),
}));

const RUN = { id: "r1", period_start: "2026-11-16", theme: "Encore", notes: null, references: null, piece_id: "p1", piece_status: "draft", open_steps: 0, agent_state: "drafted", agent_message: "Drafted by the Marketing content pipeline.", agent_piece_ids: ["p1"], created_at: "2026-11-16" } as ContentRunItem;
const show = (props: object, run: ContentRunItem = RUN) => {
  const onSaved = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RunCard onSaved={onSaved} run={run} hasAgent canStart {...props} />
    </QueryClientProvider>,
  );
  return onSaved;
};

describe("Redraft this period", () => {
  it("asks first (a second paid run) and then redrafts the run once", async () => {
    api.redraft.mockClear();
    const onSaved = show({});
    await userEvent.click(screen.getByRole("button", { name: "Redraft this period" }));
    expect(screen.getByText(/second paid Studio run/)).toBeInTheDocument();
    expect(api.redraft).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Redraft it" }));
    expect(api.redraft).toHaveBeenCalledTimes(1);
    expect(api.redraft).toHaveBeenCalledWith({ runId: "r1" });
    expect(onSaved).toHaveBeenCalled();
  });

  it("Cancel starts nothing", async () => {
    api.redraft.mockClear();
    show({});
    await userEvent.click(screen.getByRole("button", { name: "Redraft this period" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.redraft).not.toHaveBeenCalled();
  });

  it.each([
    ["in_review", "in review"],
    ["approved", "approved"],
  ])("is disabled with a plain reason while the piece is %s", (status, words) => {
    show({}, { ...RUN, piece_status: status } as ContentRunItem);
    expect(screen.getByRole("button", { name: "Redraft this period" })).toBeDisabled();
    expect(screen.getByText(new RegExp(`already ${words}`))).toBeInTheDocument();
  });

  it("is clickable while the piece is sent back for changes", () => {
    show({}, { ...RUN, piece_status: "sent_back" } as ContentRunItem);
    expect(screen.getByRole("button", { name: "Redraft this period" })).toBeEnabled();
    expect(screen.queryByText(/already/)).not.toBeInTheDocument();
  });

  it("is not offered to someone who may not start the agent, before a draft exists, or while the agent is drafting", () => {
    show({ canStart: false });
    expect(screen.queryByRole("button", { name: "Redraft this period" })).toBeNull();
  });

  it("is not offered while the agent is still drafting", () => {
    show({}, { ...RUN, agent_state: "queued" } as ContentRunItem);
    expect(screen.queryByRole("button", { name: "Redraft this period" })).toBeNull();
  });
});
