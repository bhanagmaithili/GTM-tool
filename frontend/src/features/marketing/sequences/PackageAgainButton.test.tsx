import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentRunItem } from "@/shared/api/generated/model";
import { RunCard } from "./RunCard";

const api = vi.hoisted(() => ({ again: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useChangeContentRun: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDraftContentRunNow: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRedraftContentRun: () => ({ mutateAsync: vi.fn(), isPending: false }),
  usePackageAgainContentRun: () => ({ mutateAsync: api.again, isPending: false }),
}));

const RUN = { id: "r1", period_start: "2026-11-16", theme: "Encore", notes: null, references: null, piece_id: "p1", piece_status: "approved", open_steps: 0, agent_state: "package_failed", agent_message: "The approved piece could not be packaged.", agent_piece_ids: ["p1"], created_at: "2026-11-16" } as ContentRunItem;
const show = (run: ContentRunItem = RUN, props: object = {}) => {
  const onSaved = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RunCard onSaved={onSaved} run={run} hasAgent canStart {...props} />
    </QueryClientProvider>,
  );
  return onSaved;
};

describe("Package again", () => {
  it("asks first (paid, piece unchanged, nothing sent) and then packages the run once", async () => {
    api.again.mockClear();
    const onSaved = show();
    await userEvent.click(screen.getByRole("button", { name: "Package again" }));
    expect(screen.getByText(/paid Studio run; the approved piece is not changed; nothing is posted or sent/)).toBeInTheDocument();
    expect(api.again).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Package it again" }));
    expect(api.again).toHaveBeenCalledTimes(1);
    expect(api.again).toHaveBeenCalledWith({ runId: "r1" });
    expect(onSaved).toHaveBeenCalled();
  });

  it("Cancel starts nothing", async () => {
    api.again.mockClear();
    show();
    await userEvent.click(screen.getByRole("button", { name: "Package again" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.again).not.toHaveBeenCalled();
  });

  it("is only offered when packaging failed, and not to people who can't start the agent", () => {
    show({ ...RUN, agent_state: "packaged" } as ContentRunItem);
    expect(screen.queryByRole("button", { name: "Package again" })).not.toBeInTheDocument();
  });

  it("is not offered to someone who can't edit the sequence", () => {
    show(RUN, { canStart: false });
    expect(screen.queryByRole("button", { name: "Package again" })).not.toBeInTheDocument();
  });

  it("is disabled with a plain reason when the piece is not approved", () => {
    show({ ...RUN, piece_status: "in_review" } as ContentRunItem);
    expect(screen.getByRole("button", { name: "Package again" })).toBeDisabled();
    expect(screen.getByText(/not approved/)).toBeInTheDocument();
  });
});
