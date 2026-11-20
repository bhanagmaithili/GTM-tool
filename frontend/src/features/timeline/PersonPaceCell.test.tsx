import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { PersonPace, PersonTouches } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PersonPaceCell } from "./PersonPaceCell";
import type { PaceViewer } from "./personPace";

const step = (kind: string, draft_id: string | null = null) => ({ run_id: "r5", kind, number: 5, of: 10, name: "Follow-up email", due_at: "2026-10-29T16:00:00Z", draft_id, sender_id: "rep" });
const row = (pace: Partial<PersonPace>) => ({ prospect_id: "p1", name: "Test Person", title: null, touches: [], earlier: 0, current: null, pace: { state: "on_time", late_days: null, step: null, act: null, ...pace } }) as PersonTouches;
const rep: PaceViewer = { id: "rep", canAct: true };
const show = (pace: Partial<PersonPace>, viewer: PaceViewer = rep) =>
  render(
    <TooltipProvider>
      <MemoryRouter>
        <PersonPaceCell row={row(pace)} viewer={viewer} />
      </MemoryRouter>
    </TooltipProvider>,
  );
const href = (name: RegExp) => screen.getByRole("link", { name }).getAttribute("href");

describe("PersonPaceCell", () => {
  it("says how late it is and takes its sender to the draft on Review & send", () => {
    show({ state: "late", late_days: 3, step: step("email", "d1"), act: "step" });

    expect(screen.getByText("3 days late")).toBeInTheDocument();
    expect(href(/Send the email/)).toBe("/review-send?draft=d1");
  });

  it("takes an admin to the sender's Review & send, and anyone else only to a look at the step", () => {
    show({ state: "late", late_days: 3, step: step("email", "d1"), act: "step" }, { id: "boss", isAdmin: true, canAct: true });
    expect(href(/Send the email/)).toBe("/review-send?draft=d1&rep=rep");
  });

  it("gives a teammate who didn't send it a look at the step", () => {
    show({ state: "late", late_days: 3, step: step("email", "d1"), act: "step" }, { id: "ae", canAct: true });
    expect(href(/See the step/)).toBe("/prospects/p1?tab=outreach&step=r5");
  });

  it("opens an email in an unreviewed sequence ready to send", () => {
    show({ state: "late", late_days: 3, step: step("email"), act: "step" });
    expect(href(/Send the email/)).toBe("/prospects/p1?tab=outreach&step=r5&open=1");
  });

  it("takes a call to its step without opening anything, as a call dials when its button is pressed", () => {
    show({ state: "late", late_days: 1, step: step("call"), act: "step" });

    expect(screen.getByText("1 day late")).toBeInTheDocument();
    expect(href(/Make the call/)).toBe("/prospects/p1?tab=outreach&step=r5");
  });

  it("only offers a look to someone who can't act on them", () => {
    show({ state: "late", late_days: 3, step: step("call"), act: "step" }, { id: "x", canAct: false });
    expect(href(/See the step/)).toBe("/prospects/p1?tab=outreach&step=r5");
  });

  it("links a response to their activity", () => {
    show({ state: "negative", act: "response" });

    expect(screen.getByText("Negative response")).toBeInTheDocument();
    expect(href(/See the response/)).toBe("/prospects/p1?tab=activity");
  });

  it("links the email a campaign waits on beside a manual LinkedIn step", () => {
    show({ state: "not_started", step: step("linkedin"), also: { ...step("email", "d1"), run_id: "r2" }, act: "step" });

    expect(href(/Do the LinkedIn step/)).toBe("/prospects/p1?tab=outreach&step=r5");
    expect(href(/Send the email/)).toBe("/review-send?draft=d1");
  });

  it("says do not contact, and offers nothing to do", () => {
    show({ state: "do_not_contact" });

    expect(screen.getByText("Do not contact")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("has no link when nothing is waiting on the rep", () => {
    show({ state: "on_time", step: step("call") });

    expect(screen.getByText("On time")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("names each campaign they are in: its step, what is done and whose it is, and another workspace's without a link", () => {
    const campaigns = [
      { enrollment_id: "e1", sequence_id: "s1", name: "SDR track", rep: "Sam Sdr", status: "In progress", step: 2, of: 5, done: 1, here: true },
      { enrollment_id: "e2", sequence_id: null, name: "A Partnerships campaign", rep: "Pat Partner", status: "Paused", step: null, of: 4, done: 0, here: false },
    ];
    render(
      <TooltipProvider>
        <MemoryRouter>
          <PersonPaceCell row={{ ...row({ state: "on_time" }), campaigns } as PersonTouches} viewer={rep} />
        </MemoryRouter>
      </TooltipProvider>,
    );

    expect(screen.getByRole("link", { name: "SDR track" })).toHaveAttribute("href", "/sequences/s1");
    expect(screen.getByText(/step 2 of 5 · 1 done · Sam Sdr/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "A Partnerships campaign" })).not.toBeInTheDocument();
    expect(screen.getByText(/Paused · 0 done · Pat Partner/)).toBeInTheDocument();
  });
});
