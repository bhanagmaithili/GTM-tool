import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { ResultsTab } from "./ResultsTab";

const api = vi.hoisted(() => ({ people: vi.fn() }));
const step = (number: number, fields: object) => ({ number, kind: "email", summary: `Email ${number}`, reached: 0, done: 0, waiting: 0, skipped: 0, replies: 0, meetings: 0, bounced: 0, to_come: 0, variants: {}, ...fields });
const RESULTS = {
  enrolled: 100, people: { active: 80 }, replied: 10, positive: 4, meetings: 3, bounced: 2, opted_out: 1, automatic_touches: 0, manual_touches: 120,
  steps: [step(1, { reached: 100, done: 60, waiting: 38, skipped: 2, replies: 6 }), step(2, { reached: 50, done: 20, waiting: 30, to_come: 44 }), step(3, { to_come: 80 })],
};

vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  useGetSequenceResults: () => ({ data: RESULTS, isLoading: false }),
  useListSequenceStepPeople: (...args: unknown[]) => api.people(...args),
}));
vi.mock("@/features/accounts/TierSegmentFilter", () => ({ TierSegmentFilter: () => null }));

const show = () =>
  render(
    <MemoryRouter>
      <ResultsTab detail={{ id: "s1" } as SequenceDetail} />
    </MemoryRouter>,
  );

describe("A campaign's Results tab", () => {
  beforeEach(() => {
    api.people.mockReset();
    api.people.mockReturnValue({
      data: { number: 1, state: "waiting", total: 38, people: [{ enrollment_id: "e1", prospect_id: "p1", name: "Dana Lee", title: "VP Services", account: "Acme", rep: "Ada Rep", at: "2026-11-21T10:00:00Z", campaign: "In progress" }] },
      isLoading: false,
    });
  });

  it("says how many people were added and, step by step, who is done, waiting and still to come, with a reply rate", () => {
    show();
    expect(screen.getByText("People added").parentElement).toHaveTextContent("100");
    const first = screen.getByText("1. Email 1").closest("tr")!;
    expect(within(first).getByRole("button", { name: /^Step 1: 60 done at this step/ })).toBeInTheDocument();
    expect(within(first).getByRole("button", { name: /^Step 1: 38 waiting at this step/ })).toBeInTheDocument();
    expect(within(first).getByText("10%")).toBeInTheDocument(); // 6 replies out of 60 done
    // A step nobody has reached yet is listed, with what is left of it.
    const third = screen.getByText("3. Email 3").closest("tr")!;
    expect(within(third).getByRole("button", { name: /^Step 3: 80 still to come to this step/ })).toBeInTheDocument();
    // A zero is not a button: there is nobody to name.
    expect(within(third).queryByRole("button", { name: /done at this step/ })).not.toBeInTheDocument();
  });

  it("names the people behind a number, asked for by step and state, under the same total", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /^Step 1: 38 waiting at this step/ }));

    expect(api.people).toHaveBeenLastCalledWith("s1", 1, { state: "waiting" });
    const sheet = screen.getByRole("dialog");
    expect(within(sheet).getByText("38 people waiting at this step")).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Dana Lee" })).toHaveAttribute("href", "/prospects/p1");
    expect(within(sheet).getByText("In progress · Ada Rep")).toBeInTheDocument();
  });
});
