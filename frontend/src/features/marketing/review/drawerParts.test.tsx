import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AcceptFail } from "./AcceptFail";
import { ChainProgress } from "./ChainProgress";
import { sendBackNote } from "./checkerNote";
import { EmptyDraft } from "./EmptyDraft";
import { PieceHistory } from "./PieceHistory";
import { PlainDraft } from "./PlainDraft";
import { isWords } from "./plainWords";

describe("piece drawer parts", () => {
  it("an empty draft says it waits for a theme and links to the My day task, or has no link without one", () => {
    const { rerender } = render(<MemoryRouter><EmptyDraft taskId="t9" note="No draft yet. Waiting for a theme." /></MemoryRouter>);
    expect(screen.getByText(/No draft yet\. Waiting for a theme/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the task" })).toHaveAttribute("href", "/marketing/my-day?task=t9");
    rerender(<MemoryRouter><EmptyDraft taskId={null} note="No draft yet. Write it here." /></MemoryRouter>);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("No draft yet. Write it here.")).toBeInTheDocument(); // the server's words, verbatim: nothing is worded on the client
  });

  it("approving a failed Checker needs a reason", async () => {
    const onApprove = vi.fn();
    render(<AcceptFail busy={false} onApprove={onApprove} onCancel={vi.fn()} />);
    expect(screen.getByText("Why accept the fail?")).toBeInTheDocument();
    const go = screen.getByRole("button", { name: "Approve with this reason" });
    expect(go).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox"), "In the contract");
    await userEvent.click(go);
    expect(onApprove).toHaveBeenCalledWith("In the contract");
  });

  it("the send-back note is prefilled with the Checker fixes, only for someone who can send it back", () => {
    const base = { can_review: true, check_rows: [{ id: "C1", name: "", result: "fail", flags: [{ issue: "x", fix: "Cut the claim", evidence: "", location: "" }] }, { id: "C2", name: "", result: "warn", flags: [{ issue: "", fix: "Add a source", evidence: "", location: "" }] }, { id: "C3", name: "", result: "pass", flags: [] }] };
    expect(sendBackNote(base as never)).toBe("Send back: (1) Cut the claim (2) Add a source");
    expect(sendBackNote({ ...base, can_review: false } as never)).toBe("");
    expect(sendBackNote({ can_review: true, check_rows: [], check_issues: [{ rule: "R", excerpt: "", severity: "", fix: "Fix it" }] } as never)).toBe("Send back: (1) Fix it");
    expect(sendBackNote({ can_review: true, check_rows: [], check_issues: [] } as never)).toBe("");
  });

  it("an author who owns a step sees Write (name), nobody else's step changes", () => {
    const steps = [
      { label: "Head approval", state: "current", role: null, approver: { id: "u1", name: "Harika" } },
      { label: "Final", state: "waiting", role: null, approver: { id: "u2", name: "Raghav" } },
    ];
    render(<ChainProgress steps={steps as never} authorId="u1" />);
    expect(screen.getByText("Write (Harika)")).toBeInTheDocument();
    expect(screen.queryByText("Head approval")).toBeNull();
    expect(screen.getByText("Final")).toBeInTheDocument();
  });

  it("history names a person or the sequence, never Someone, and shows the zone", () => {
    const events = [{ id: "e1", kind: "created", by: null, by_label: "The Newsletter sequence", body: null, created_at: "2026-11-18T05:00:00" }, { id: "e2", kind: "submitted", by: { id: "u1", name: "Harika" }, by_label: "Harika", body: null, created_at: "2026-11-18T06:00:00" }];
    render(<PieceHistory events={events as never} />);
    expect(screen.getByText("The Newsletter sequence")).toBeInTheDocument();
    expect(screen.getByText("Harika")).toBeInTheDocument();
    expect(screen.queryByText("Someone")).toBeNull();
  });

  it("a draft nobody here can edit renders its Markdown", () => {
    render(<PlainDraft text="We are at **Encore**." />);
    expect(screen.getByText("Encore").tagName).toBe("STRONG");
    expect(screen.queryByText(/\*\*/)).toBeNull();
    expect(isWords("{\"a\":1}")).toBe(false);
    expect(isWords("Plain words")).toBe(false);
    expect(isWords("## Heading\nwords")).toBe(true);
  });
});
