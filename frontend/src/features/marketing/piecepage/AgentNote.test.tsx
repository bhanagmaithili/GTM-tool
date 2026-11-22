import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { AgentNote } from "./AgentNote";

const again = vi.hoisted(() => ({ mutateAsync: vi.fn().mockResolvedValue({}) }));
vi.mock("@/shared/api/generated/content/content", () => ({ usePackageAgainContentRun: () => ({ mutateAsync: again.mutateAsync, isPending: false }) }));

const piece = (over: Record<string, unknown> = {}) => ({ id: "p1", status: "approved", ...over }) as unknown as ContentPieceDetail;
const show = (p: ContentPieceDetail, note: string | null) => render(<QueryClientProvider client={new QueryClient()}><AgentNote piece={p} note={note} onSaved={vi.fn()} /></QueryClientProvider>);

afterEach(cleanup);

describe("AgentNote", () => {
  it("shows nothing when the run has nothing to say and there is nothing to retry", () => {
    const { container } = show(piece(), null);
    expect(container).toBeEmptyDOMElement();
  });

  it("says what the run says in plain words, with no button when packaging cannot be retried", () => {
    show(piece(), "Drafting: the agent is writing the draft in Studio. Nothing is posted or sent.");
    expect(screen.getByText(/Drafting: the agent is writing/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Package again" })).toBeNull();
  });

  it("offers Package again on an approved piece with no package, asks first and calls the run's endpoint once", async () => {
    show(piece({ run_actions: { run_id: "r1", can_package_again: true } }), "Not packaged: Pick the agent for this step first.");
    expect(screen.getByText(/Not packaged: Pick the agent/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Package again" }));
    expect(again.mutateAsync).not.toHaveBeenCalled(); // asks first
    await userEvent.click(screen.getByRole("button", { name: "Package it again" }));
    expect(again.mutateAsync).toHaveBeenCalledWith({ runId: "r1" });
  });
});
