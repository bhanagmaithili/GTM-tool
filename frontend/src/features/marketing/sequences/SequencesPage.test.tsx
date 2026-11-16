import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ContentSequenceItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { SequencesPage } from "./SequencesPage";

const api = vi.hoisted(() => ({ list: { data: [] as unknown[], isLoading: false, error: null as unknown }, settings: { data: { runner_on: false, agent_on: false, agent_ready: false } }, me: { data: { is_admin: false } }, put: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentSequences: () => api.list,
  useGetContentSequenceSettings: () => api.settings,
  getGetContentSequenceSettingsQueryKey: () => ["settings"],
  getGetContentSequenceQueryKey: () => ["one"],
  getListContentSequencesQueryKey: () => ["list"],
  usePutContentSequenceSettings: () => ({ mutateAsync: api.put, isPending: false }),
  useCreateContentSequence: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGetContentSequence: () => ({ data: undefined, isLoading: true, error: null }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => api.me }));

const SEQ = { id: "s1", name: "Weekly LinkedIn post", channel: "LinkedIn company page", program: null, piece_kind: "post", rhythm: "weekly", interval_days: null, start_date: "2026-11-16", status: "approved", owner: { id: "u1", name: "Harika" }, approver: { id: "u2", name: "Raghav" }, approved_at: null, steps: 4, next_due: "2026-11-23", last_run: "2026-11-16", can_edit: true, can_submit: false, can_approve: false } as ContentSequenceItem;

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <SequencesPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Marketing Sequences", () => {
  it("says so when there are none and offers a new one", async () => {
    api.list.data = [];
    show();
    expect(screen.getByText("No sequences yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /New sequence/ }));
    expect(screen.getByText("Start sequence")).toBeInTheDocument();
  });

  it("lists a sequence with its status, rhythm, steps and next period; the runner switch is for admins only", () => {
    api.list.data = [SEQ];
    show();
    expect(screen.getByText("Weekly LinkedIn post")).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText(/Every week · 4 steps · next/)).toBeInTheDocument();
    expect(screen.queryByText("Daily runner")).toBeNull();
  });

  it("shows an admin the daily runner switch, off", () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    show();
    expect(screen.getByText("Daily runner")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Daily runner" })).not.toBeChecked();
  });

  it("shows an admin the Agent drafting switch, off, and says the Studio slots are not on yet", async () => {
    api.me.data = { is_admin: true };
    api.list.data = [SEQ];
    show();
    expect(screen.getByRole("switch", { name: "Agent drafting" })).not.toBeChecked();
    expect(screen.getByText(/slots .* are not both on yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Agent drafting" }));
    expect(api.put).toHaveBeenCalledWith({ data: { agent_on: true } });
  });
});
