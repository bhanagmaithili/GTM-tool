import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AccountHoldView, MeRead } from "@/shared/api/generated/model";
import { AccountHoldBanner } from "./AccountHoldBanner";

const api = vi.hoisted(() => ({ resume: vi.fn(), holds: [] as unknown[], asked: vi.fn() }));
let me: Partial<MeRead> = {};

vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  resumeAccountHold: api.resume,
  useListAccountHolds: (params: unknown) => {
    api.asked(params);
    return { data: api.holds };
  },
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: me }) }));

const hold = (fields: Partial<AccountHoldView> = {}): AccountHoldView =>
  ({ id: "h1", company_id: "a1", company_name: "Hold Co", reason: "do_not_contact", reason_label: "Do not contact", comment: "Asked us to stop.", resume_on: null, created_at: "2026-11-10T10:00:00Z", review_status: "approved", placed_by: "Pat Rep", ...fields }) as AccountHoldView;

function show() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(
    <QueryClientProvider client={client}>
      <AccountHoldBanner accountId="a1" accountName="Hold Co" />
    </QueryClientProvider>,
  );
  return { ...view, invalidate };
}

describe("Account hold banner", () => {
  beforeEach(() => {
    api.resume.mockReset();
    api.resume.mockResolvedValue(undefined);
    api.asked.mockReset();
    api.holds = [hold()];
    me = { id: "u1", role: "ae", is_admin: false };
  });

  it("shows nothing for an account that isn't on hold", () => {
    api.holds = [];
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
    expect(api.asked).toHaveBeenCalledWith({ company_id: "a1" });
  });

  it("tells a rep why, since when and who, with no Resume button", () => {
    show();
    expect(screen.getByText(/^On hold: Do not contact: Asked us to stop\., since .*2026.*, by Pat Rep$/)).toBeInTheDocument();
    expect(screen.getByText(/Nobody here can be added to a campaign until it is resumed\. The rep who put it on hold resumes it on Review & send, or an admin resumes it here\./)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Resume" })).not.toBeInTheDocument();
  });

  it("gives no Resume button to an admin who is view-only", () => {
    me = { id: "u2", role: "admin", is_admin: true, view_only: true };
    show();
    expect(screen.queryByRole("button", { name: "Resume" })).not.toBeInTheDocument();
  });

  it("lets an admin resume it with a comment, and reads everything again", async () => {
    me = { id: "u2", role: "admin", is_admin: true };
    const { invalidate } = show();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    const buttons = screen.getAllByRole("button", { name: "Resume" });
    const confirm = buttons[buttons.length - 1];
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Why it's starting again"), { target: { value: " Litify asked to start " } });
    fireEvent.click(confirm);

    await waitFor(() => expect(api.resume).toHaveBeenCalledWith("h1", { comment: "Litify asked to start" }));
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
  });

  it("says until when for a hold with a resume date", () => {
    api.holds = [hold({ resume_on: "2026-12-01", placed_by: null })];
    show();
    expect(screen.getByText(/Nobody here can be added to a campaign until .*2026.*, or until it is resumed\./)).toBeInTheDocument();
    expect(screen.queryByText(/, by /)).not.toBeInTheDocument();
  });
});
