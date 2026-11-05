import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { RunView } from "@/shared/api/generated/model";
import { RunRow } from "./RunRow";

vi.mock("./StepActionButton", () => ({ StepActionButton: () => <button type="button">Do it</button> }));

const run = (patch: Partial<RunView>): RunView =>
  ({ id: "r1", number: 1, kind: "linkedin", kind_label: "LinkedIn", status: "waiting", status_label: "Waiting", summary: "Connect on LinkedIn", due_at: null, done_at: null, subject: null, body: null, attention: null, outcome: null, task_id: "t1", can_edit: false, can_send: false, can_draft: false, ...patch }) as RunView;
const show = (r: RunView) => render(<ul><RunRow run={r} prospectId="p1" live onReview={vi.fn()} onSkip={vi.fn()} onRetry={vi.fn()} onCallStep={vi.fn()} onTouchStep={vi.fn()} onChanged={vi.fn()} /></ul>);

describe("RunRow", () => {
  it("offers a manual LinkedIn step's task, without a Skip that would move the campaign on", () => {
    show(run({ outcome: "manual_task" }));

    expect(screen.getByText("Waiting")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Do it" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Skip/ })).not.toBeInTheDocument();
  });

  it("shows a message waiting for an acceptance with nothing to do on it", () => {
    show(run({ outcome: "waiting_accept", status_label: "Waiting for acceptance", task_id: null }));

    expect(screen.getByText("Waiting for acceptance")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("keeps Skip on a step the campaign is waiting for", () => {
    show(run({}));

    expect(screen.getByRole("button", { name: /Skip/ })).toBeInTheDocument();
  });

  it("has no Skip on a held step, and says why it won't send", () => {
    const why = "Not sent: finance titles aren't targeted. End the campaign.";
    show(run({ held: why }));

    expect(screen.getByText(why)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Skip/ })).not.toBeInTheDocument();
  });

  it("offers nothing on a held LinkedIn step: logging it would complete the step", () => {
    show(run({ held: "Not sent: Studytube is marked Not a fit. Pause the account, or end the campaign." }));

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
