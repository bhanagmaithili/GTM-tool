import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PauseView } from "@/shared/api/generated/model";
import { PauseCampaignButton } from "./PauseCampaignButton";
import { PauseCampaignDialog, ResumeCampaignDialog } from "./PauseDialogs";
import { PausedCampaigns } from "./PausedCampaigns";

const api = vi.hoisted(() => ({ pause: vi.fn(), resume: vi.fn() }));

vi.mock("@/shared/api/generated/outreach/outreach", () => ({ pauseForReview: api.pause, resumeCampaign: api.resume }));
vi.mock("@/features/prospects/AddProspectDialog", () => ({ AddProspectDialog: ({ account }: { account?: { name: string } }) => <div>New contact at {account?.name}</div> }));

const WHY = "They replied and want to talk next week.";

describe("Pausing a campaign", () => {
  beforeEach(() => {
    for (const mock of Object.values(api)) mock.mockReset();
    api.pause.mockResolvedValue({ batch_id: "b1", review_status: "pending", paused: 1, accounts: 0, skipped: [] });
    api.resume.mockResolvedValue({});
  });

  it("can't be confirmed without a reason and a real comment", async () => {
    const done = vi.fn();
    render(<PauseCampaignDialog target={{ enrollmentId: "e1", name: "Dana" }} onClose={vi.fn()} onDone={done} />);
    const go = screen.getByRole("button", { name: "Pause campaign" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("What happened"), { target: { value: WHY } });
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "replied_not_now" } });
    fireEvent.change(screen.getByLabelText("What happened"), { target: { value: "Too short            " } });
    expect(go.disabled).toBe(true);
    expect(screen.getByText("6 more characters")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("What happened"), { target: { value: WHY } });
    fireEvent.change(screen.getByLabelText("Resume on (optional)"), { target: { value: "2026-12-01" } });
    fireEvent.click(go);
    await waitFor(() => expect(api.pause).toHaveBeenCalledWith({ reason: "replied_not_now", comment: WHY, resume_on: "2026-12-01", scope: "person", enrollment_ids: ["e1"] }));
    await waitFor(() => expect(done).toHaveBeenCalledWith("replied_not_now"));
  });

  it("pauses a whole account", async () => {
    render(<PauseCampaignDialog target={{ companyId: "c1", name: "Acme" }} onClose={vi.fn()} onDone={vi.fn()} />);
    expect(screen.getByText("Pause all campaigns at Acme?")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "account_on_hold" } });
    fireEvent.change(screen.getByLabelText("What happened"), { target: { value: WHY } });
    fireEvent.click(screen.getByRole("button", { name: "Pause all" }));
    await waitFor(() => expect(api.pause).toHaveBeenCalledWith({ reason: "account_on_hold", comment: WHY, scope: "account", company_ids: ["c1"] }));
  });

  it("holds an account when nothing is running there, and says so", async () => {
    api.pause.mockResolvedValue({ batch_id: "b1", review_status: "pending", paused: 0, held: 1, accounts: 1, skipped: [] });
    const done = vi.fn();
    render(<PauseCampaignDialog target={{ companyId: "c1", name: "Acme" }} onClose={vi.fn()} onDone={done} />);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "account_on_hold" } });
    fireEvent.change(screen.getByLabelText("What happened"), { target: { value: WHY } });
    fireEvent.click(screen.getByRole("button", { name: "Pause all" }));

    await waitFor(() => expect(done).toHaveBeenCalledWith("account_on_hold"));
    expect(api.pause).toHaveBeenCalledWith(expect.objectContaining({ scope: "account", company_ids: ["c1"] }));
  });

  it("offers Mark not a fit on a whole account, and not on one person's campaign", () => {
    const { unmount } = render(<PauseCampaignDialog target={{ companyId: "c1", name: "Acme" }} onClose={vi.fn()} onDone={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Mark not a fit" })).toBeInTheDocument();
    unmount();
    render(<PauseCampaignDialog target={{ enrollmentId: "e1", name: "Dana" }} onClose={vi.fn()} onDone={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Mark not a fit" })).toBeNull();
  });

  it("from a card, pauses this prospect or, if chosen, the whole account, and goes to review", async () => {
    render(<PauseCampaignDialog target={{ enrollmentId: "e1", name: "Dana", account: { id: "a1", name: "Acme" } }} onClose={vi.fn()} onDone={vi.fn()} />);
    expect((screen.getByLabelText("Pause for") as HTMLSelectElement).value).toBe("person");
    fireEvent.change(screen.getByLabelText("Pause for"), { target: { value: "account" } });
    expect(screen.getByText("Pause all campaigns at Acme?")).toBeTruthy();
    expect(screen.getByText(/Annie reviews every pause/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "account_on_hold" } });
    fireEvent.change(screen.getByLabelText("What happened"), { target: { value: WHY } });
    fireEvent.click(screen.getByRole("button", { name: "Pause all" }));
    await waitFor(() => expect(api.pause).toHaveBeenCalledWith({ reason: "account_on_hold", comment: WHY, scope: "account", company_ids: ["a1"] }));
  });

  it("Pause account starts on the whole account", () => {
    render(<PauseCampaignButton enrollmentId="e1" name="Dana" account={{ id: "a1", name: "Acme" }} scope="account" onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Pause account/ }));
    expect((screen.getByLabelText("Pause for") as HTMLSelectElement).value).toBe("account");
  });

  it("opens the new-contact form on the same account when someone was referred", async () => {
    render(<PauseCampaignButton enrollmentId="e1" name="Dana" account={{ id: "a1", name: "Acme" }} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Pause campaign/ }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "referred_to_someone_else" } });
    fireEvent.change(screen.getByLabelText("What happened"), { target: { value: WHY } });
    fireEvent.click(screen.getAllByRole("button", { name: /Pause campaign/ }).pop() as HTMLElement);
    expect(await screen.findByText("New contact at Acme")).toBeTruthy();
  });

  it("needs a comment to resume, and says held steps get written again", async () => {
    const done = vi.fn();
    render(<ResumeCampaignDialog pauseId="p1" name="Dana" onClose={vi.fn()} onDone={done} />);
    expect(screen.getByText(/written again with the latest context/)).toBeTruthy();
    const go = screen.getByRole("button", { name: "Resume" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Why it's starting again"), { target: { value: "We spoke" } });
    fireEvent.click(go);
    await waitFor(() => expect(api.resume).toHaveBeenCalledWith("p1", { comment: "We spoke" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
  });

  it("lists what's paused with why, and resumes from there", async () => {
    const pause: PauseView = { id: "p1", enrollment_id: "e1", contact_id: "c1", contact_name: "Dana Lee", company_id: "a1", company_name: "Acme", rep_name: "Ada", reason: "replied_not_now", reason_label: "Replied: not now", comment: WHY, resume_on: "2026-12-01", created_at: "2026-11-01T10:00:00Z", resumed_at: null, resume_comment: null };
    const changed = vi.fn();
    render(
      <MemoryRouter>
        <PausedCampaigns paused={[pause]} onChanged={changed} />
      </MemoryRouter>,
    );
    expect(screen.getByText(`Replied: not now: ${WHY}`)).toBeTruthy();
    expect(screen.getByText(/Back to you on/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Resume/ }));
    fireEvent.change(screen.getByLabelText("Why it's starting again"), { target: { value: "Back on" } });
    fireEvent.click(screen.getAllByRole("button", { name: /Resume/ }).pop() as HTMLElement);
    await waitFor(() => expect(changed).toHaveBeenCalled());
  });

  it("shows nothing when nothing's paused", () => {
    const { container } = render(
      <MemoryRouter>
        <PausedCampaigns paused={[]} onChanged={vi.fn()} />
      </MemoryRouter>,
    );
    expect(container.textContent).toBe("");
  });
});
