import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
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
    expect(api.people).toHaveBeenLastCalledWith("s1", { status: undefined, q: undefined });
    fireEvent.click(screen.getByRole("radio", { name: "Mine" }));
    expect(api.people).toHaveBeenLastCalledWith("s1", { status: undefined, q: undefined, mine: true });
    fireEvent.click(screen.getByRole("radio", { name: "All" }));
    fireEvent.click(screen.getByRole("button", { name: /^SDR/ }));
    expect(screen.queryByRole("menuitemcheckbox", { name: /Pravalika/ })).toBeNull();
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: /Mahesh/ }));
    expect(api.people).toHaveBeenLastCalledWith("s1", { status: undefined, q: undefined, sdr: ["u-sdr"] });
  });
});
