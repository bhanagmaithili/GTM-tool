import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { PublishDialog } from "./PublishDialog";
import type { DraftSteps } from "./useDraftSteps";

vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  usePublishSequence: () => ({ mutateAsync: vi.fn(), isPending: false }),
  getGetSequenceDetailQueryKey: (id: string) => ["sequence", id],
  getListSequencesQueryKey: () => ["sequences"],
}));

function show(shared: boolean) {
  const detail = { id: "s1", version: 0, shared, people: { active: 0, paused: 0 } } as unknown as SequenceDetail;
  const draft = { problems: [[]], steps: [{}], flush: vi.fn() } as unknown as DraftSteps;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <PublishDialog detail={detail} draft={draft} onClose={vi.fn()} />
    </QueryClientProvider>,
  );
}

describe("PublishDialog", () => {
  it("says the team can add people to a shared sequence", () => {
    show(true);
    expect(screen.getByText(/you and the team can add people/)).toBeInTheDocument();
  });

  it("doesn't promise the team a private sequence", () => {
    show(false);
    expect(screen.getByText(/It goes live: you can add people/)).toBeInTheDocument();
    expect(screen.queryByText(/the team/)).not.toBeInTheDocument();
  });
});
