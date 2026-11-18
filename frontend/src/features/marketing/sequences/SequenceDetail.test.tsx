import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SequenceDetail } from "./SequenceDetail";

const api = vi.hoisted(() => ({ approve: vi.fn().mockResolvedValue({}), seq: { data: undefined as unknown, isLoading: false, error: null as unknown } }));
vi.mock("@/shared/api/generated/content/content", () => {
  const mutation = () => ({ mutateAsync: vi.fn(), isPending: false });
  return {
    getGetContentSequenceQueryKey: () => ["one"],
    getListContentSequencesQueryKey: () => ["list"],
    useGetContentSequence: () => api.seq,
    useApproveContentSequence: () => ({ mutateAsync: api.approve, isPending: false }),
    useChangeContentSequence: mutation,
    usePauseContentSequence: mutation,
    usePutContentSequenceSteps: mutation,
    useSendBackContentSequence: mutation,
    useSubmitContentSequence: mutation,
  };
});
vi.mock("./OwnerPicker", () => ({ OwnerPicker: () => null }));
vi.mock("./Approvers", () => ({ Approvers: () => null }));
vi.mock("./ThemeRequest", () => ({ ThemeRequest: () => null }));
vi.mock("./AudienceMotion", () => ({ AudienceMotion: () => null }));
vi.mock("./StepsEditor", () => ({ StepsEditor: () => null }));
vi.mock("./RunCard", () => ({ RunCard: () => null }));
vi.mock("@/features/controlpanel/TargetEditor", () => ({ TargetEditor: () => null }));

const base = { id: "s1", name: "Blog articles", channel: "Blog articles", program: null, piece_kind: "article", rhythm: "weekly", interval_days: null, start_date: "2026-11-16", status: "awaiting_approval", owner: { id: "u1", name: "Harika" }, approver: { id: "u2", name: "Raghav" }, approver_role: null, second_approver: null, second_approver_role: null, approval_stage: 0, next_due: null, runs: [], can_edit: false, can_submit: false, can_approve: true, motion: null, persona: null };
const agentStep = { id: "a", kind: "agent", agent: "pipeline", label: "Draft the article", position: 1, offset_days: 1 };
const personStep = { id: "b", kind: "agent", agent: null, label: "Draft the post", position: 1, offset_days: 1 };

function open(extra: object) {
  api.seq.data = { ...base, ...extra };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SequenceDetail id="s1" team={[]} onClose={vi.fn()} />
    </QueryClientProvider>,
  );
}

describe("Approving a sequence an agent drafts", () => {
  beforeEach(() => api.approve.mockClear());

  it("keeps Approve off until a motion and a persona are filled, then sends them with the approval", async () => {
    open({ step_list: [agentStep] });
    const approve = screen.getByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Motion"), "M3");
    expect(approve).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Persona"), "SI alliance lead");
    expect(approve).toBeEnabled();
    await userEvent.click(approve);
    expect(api.approve).toHaveBeenCalledWith({ sequenceId: "s1", data: { motion: "M3 SI partners", persona: "SI alliance lead" } });
  });

  it("opens ready to approve when the motion and persona are already written on the sequence", async () => {
    open({ step_list: [agentStep], motion: "M2 - mid-market", persona: "Head of Implementation" });
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });

  it("does not hold back a sequence nobody's agent drafts", async () => {
    open({ step_list: [personStep] });
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledWith({ sequenceId: "s1", data: {} });
  });
});
