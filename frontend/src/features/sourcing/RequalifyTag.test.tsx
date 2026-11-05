import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ReturnTag } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { RequalifyTag } from "./RequalifyTag";

const show = (tag: Partial<ReturnTag> | null) =>
  render(
    <TooltipProvider>
      <RequalifyTag tag={tag as ReturnTag | null} />
    </TooltipProvider>,
  );

describe("RequalifyTag", () => {
  it("says it's being re-qualified, and then the verdict", () => {
    show({ status: "queued", why: "snooze_woke" });
    expect(screen.getByText("Re-qualifying")).toBeInTheDocument();
  });

  it("marks Needs review as Annie's to verify until she approves", () => {
    const { unmount } = show({ status: "decided", verdict: "Needs review", why: "unignored", approved: false });
    expect(screen.getByText("Needs review: verify")).toBeInTheDocument();
    unmount();
    show({ status: "decided", verdict: "Needs review", why: "unignored", approved: true });
    expect(screen.getByText("Needs review: approved")).toBeInTheDocument();
  });

  it("shows a Non-target as recorded, and nothing for an account that never came back", () => {
    const { unmount } = show({ status: "decided", verdict: "Non-target", reason: "Too small", why: "review_date_passed", approved: false });
    expect(screen.getByText("Re-qualified: Non-target")).toBeInTheDocument();
    unmount();
    const { container } = show(null);
    expect(container).toBeEmptyDOMElement();
  });
});
