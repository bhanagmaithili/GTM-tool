import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AccountHoldView } from "@/shared/api/generated/model";
import { AccountHolds } from "./AccountHolds";

const api = vi.hoisted(() => ({ resume: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ resumeAccountHold: api.resume }));

const hold = (fields: Partial<AccountHoldView> = {}): AccountHoldView => ({ id: "h1", company_id: "a1", company_name: "Hold Co", reason: "account_on_hold", reason_label: "Account on hold", comment: "Waiting on their budget cycle.", resume_on: null, created_at: "2026-11-06T10:00:00Z", review_status: "pending", ...fields }) as AccountHoldView;

function show(holds: AccountHoldView[], onChanged = vi.fn()) {
  render(
    <MemoryRouter>
      <AccountHolds holds={holds} onChanged={onChanged} />
    </MemoryRouter>,
  );
  return onChanged;
}

describe("Accounts on hold", () => {
  beforeEach(() => {
    api.resume.mockReset();
    api.resume.mockResolvedValue(undefined);
  });

  it("shows nothing when nothing is held", () => {
    const { container } = render(<MemoryRouter><AccountHolds holds={[]} onChanged={vi.fn()} /></MemoryRouter>);
    expect(container).toBeEmptyDOMElement();
  });

  it("lists the account, why, that nothing new starts, and that Annie hasn't reviewed it yet", () => {
    show([hold({ resume_on: "2026-12-01" })]);

    expect(screen.getByRole("link", { name: "Hold Co" })).toHaveAttribute("href", "/accounts/a1");
    expect(screen.getByText("Account on hold: Waiting on their budget cycle.")).toBeInTheDocument();
    expect(screen.getByText(/Nothing new starts or is written for it, until/)).toBeInTheDocument();
    expect(screen.getByText("Waiting for Annie's review")).toBeInTheDocument();
  });

  it("resumes with a reason", async () => {
    const onChanged = show([hold()]);
    fireEvent.click(screen.getByRole("button", { name: /Resume/ }));
    const go = screen.getByRole("button", { name: "Resume" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("Why it's starting again"), { target: { value: "Their budget came through" } });
    fireEvent.click(go);

    await waitFor(() => expect(api.resume).toHaveBeenCalledWith("h1", { comment: "Their budget came through" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });
});
