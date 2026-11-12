import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PeopleTab } from "./PeopleTab";

const api = vi.hoisted(() => ({ people: vi.fn() }));
vi.mock("@/shared/api/generated/sequences/sequences", async (load) => ({
  ...(await load<object>()),
  useListSequencePeople: api.people,
  usePauseEnrollment: () => ({ mutate: vi.fn() }),
  useResumeEnrollment: () => ({ mutate: vi.fn() }),
  useRemoveEnrollment: () => ({ mutate: vi.fn() }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({
  useListTeamMembers: () => ({ data: [{ id: "u-ae", name: "Pravalika", role: "ae" }, { id: "u-sdr", name: "Mahesh", role: "sdr" }] }),
}));
vi.mock("./ValidateFlagged", () => ({ ValidateFlagged: () => null }));
vi.mock("./MissingData", () => ({ MissingData: () => null }));

const detail = { id: "s1", reviewed: true, people: { queued: 0, active: 2, paused: 0, completed: 0, stopped: 0, removed: 0 } } as unknown as SequenceDetail;

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <PeopleTab detail={detail} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("a campaign's people", () => {
  beforeEach(() => {
    api.people.mockReset();
    api.people.mockReturnValue({ data: { items: [], counts: detail.people }, isLoading: false });
  });

  it("filters to Mine, or by AE, SDR or rep", () => {
    show();
    expect(api.people).toHaveBeenLastCalledWith("s1", { limit: 100, offset: 0, status: undefined, q: undefined });
    fireEvent.click(screen.getByRole("radio", { name: "Mine" }));
    expect(api.people).toHaveBeenLastCalledWith("s1", { limit: 100, offset: 0, status: undefined, q: undefined, mine: true });
    fireEvent.click(screen.getByRole("radio", { name: "All" }));
    fireEvent.click(screen.getByRole("button", { name: /^SDR/ }));
    expect(screen.queryByRole("menuitemcheckbox", { name: /Pravalika/ })).toBeNull();
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: /Mahesh/ }));
    expect(api.people).toHaveBeenLastCalledWith("s1", { limit: 100, offset: 0, status: undefined, q: undefined, sdr: ["u-sdr"] });
  });

  it("pages through everyone, and a changed choice goes back to the first page", async () => {
    const row = (id: string) => ({ enrollment_id: id, status: "active", status_label: "In progress", prospect: { id: `p-${id}`, name: `Person ${id}` }, step: 0, total: 3, enrolled_at: "2026-11-10T10:00:00", sender: null });
    api.people.mockReturnValue({ data: { items: [row("a")], counts: detail.people, total: 250 }, isLoading: false });
    show();
    await userEvent.click(screen.getByRole("button", { name: /next/i }));
    expect(api.people).toHaveBeenLastCalledWith("s1", { limit: 100, offset: 100, status: undefined, q: undefined });
    fireEvent.click(screen.getByRole("radio", { name: "Mine" }));
    expect(api.people).toHaveBeenLastCalledWith("s1", { limit: 100, offset: 0, status: undefined, q: undefined, mine: true });
  });

  it("someone waiting for room has the same menu, with Take out and no Pause", async () => {
    const row = (id: string, status: string) => ({ enrollment_id: id, status, status_label: status, prospect: { id: `p-${id}`, name: `Person ${id}` }, step: 0, total: 3, enrolled_at: "2026-11-10T10:00:00", sender: null });
    api.people.mockReturnValue({ data: { items: [row("a", "queued"), row("b", "completed")], counts: detail.people }, isLoading: false });
    show();
    expect(screen.queryByRole("button", { name: "Actions for Person b" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Actions for Person a" }));
    expect(await screen.findByRole("menuitem", { name: /Take out of the sequence/ })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: /Pause/ })).toBeNull();
  });

  it("someone who hasn't started for another reason reads Not started with the reason, and only room reads Waiting for room", async () => {
    const row = (id: string, waiting_note: string | null) => ({ enrollment_id: id, status: "queued", status_label: "Waiting for room", waiting_note, prospect: { id: `p-${id}`, name: `Person ${id}` }, step: 0, total: 3, enrolled_at: "2026-11-10T10:00:00", sender: null });
    api.people.mockReturnValue({ data: { items: [row("a", "Acme is marked Not a fit."), row("b", null)], counts: detail.people }, isLoading: false });
    show();
    expect(screen.getByText("Not started")).toBeInTheDocument();
    expect(screen.getByText("Acme is marked Not a fit.")).toBeInTheDocument();
    expect(screen.getAllByText("Waiting for room")).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Actions for Person a" }));
    expect(await screen.findByRole("menuitem", { name: /Take out of the sequence/ })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: /Pause/ })).toBeNull();
  });
});
