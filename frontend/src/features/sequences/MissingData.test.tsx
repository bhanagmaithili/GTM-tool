import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { MissingData } from "./MissingData";

const api = vi.hoisted(() => ({ counts: vi.fn(), status: vi.fn(), plan: vi.fn(), start: vi.fn() }));
vi.mock("@/shared/api/generated/re-enrich/re-enrich", async (load) => ({
  ...(await load<object>()),
  useGetMissingData: api.counts,
  useGetReEnrich: api.status,
  usePlanReEnrich: () => ({ mutate: api.plan, data: { asked: 3, not_asked: 1, not_asked_why: { "phone needed by the step, but below Director: not asked": 1 }, phones: 1, linkedins: 2, emails: 0, apollo_credits_worst_case: 5, apollo_on: true, studio_ready: true, note: null, recent: 1, not_found: 0, running: 0, skipped: ["Dana Lee: looked up by Bo Admin on 11 Nov 10:00 UTC"], last_by: "Bo Admin", last_at: "2026-11-11T10:00:00" }, isPending: false }),
  useStartReEnrich: () => ({ mutate: api.start, isPending: false }),
}));

function show(picked: "phone" | "linkedin" | null = null, onPick = vi.fn()) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MissingData sequenceId="s1" picked={picked} onPick={onPick} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return onPick;
}

describe("people missing a phone or LinkedIn on a campaign", () => {
  beforeEach(() => {
    api.status.mockReturnValue({ data: { job_id: null, running: false } });
  });

  it("shows both counts to everyone, each filtering the list, and no Re-enrich without admin", () => {
    api.counts.mockReturnValue({ data: { people: 10, phone: 4, linkedin: 1, can_re_enrich: false } });
    const onPick = show();
    fireEvent.click(screen.getByRole("button", { name: "4 people missing a phone" }));
    expect(onPick).toHaveBeenCalledWith("phone");
    expect(screen.getByRole("button", { name: "1 person missing LinkedIn" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Re-enrich/ })).toBeNull();
  });

  it("gives an admin Re-enrich with a confirm step that says the count and the credits before anything starts", () => {
    api.counts.mockReturnValue({ data: { people: 10, phone: 4, linkedin: 2, can_re_enrich: true } });
    show();
    fireEvent.click(screen.getByRole("button", { name: /Re-enrich/ }));
    expect(screen.getByText(/Look up 3 people/)).toBeTruthy();
    expect(screen.getByText(/up to 5 credits/)).toBeTruthy();
    expect(api.start).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Look up 3" }));
    expect(api.start).toHaveBeenCalledWith({ sequenceId: "s1", data: { fields: ["phone", "linkedin"], try_again: false } }, expect.anything());
  });

  it("says who is left out and who started the last one, and Try again anyway asks the plan again with it on", () => {
    api.counts.mockReturnValue({ data: { people: 10, phone: 4, linkedin: 2, can_re_enrich: true } });
    show();
    fireEvent.click(screen.getByRole("button", { name: /Re-enrich/ }));
    expect(screen.getByText(/Dana Lee: looked up by Bo Admin/)).toBeTruthy();
    expect(screen.getByText(/Last started by Bo Admin/)).toBeTruthy();
    expect(screen.getByText("Charges nothing for people left out.")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /Try again anyway/ }));
    expect(api.plan).toHaveBeenLastCalledWith({ sequenceId: "s1", data: { fields: ["phone", "linkedin"], try_again: true } });
    fireEvent.click(screen.getByRole("button", { name: "Look up 3" }));
    expect(api.start).toHaveBeenCalledWith({ sequenceId: "s1", data: { fields: ["phone", "linkedin"], try_again: true } }, expect.anything());
  });

  it("reports what a finished job found and what is still missing", () => {
    api.counts.mockReturnValue({ data: { people: 10, phone: 3, linkedin: 0, can_re_enrich: true } });
    api.status.mockReturnValue({ data: { job_id: "j", running: false, batches: 1, batches_done: 1, phone_found: 2, linkedin_found: 2, phone_missing: 3, linkedin_missing: 0 } });
    show();
    expect(screen.getByRole("status").textContent).toContain("found 2 phones and 2 LinkedIn addresses; 3 phones and 0 LinkedIn still missing");
  });
});
