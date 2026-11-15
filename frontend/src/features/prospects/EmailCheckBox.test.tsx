import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "@/shared/api/generated/email-check/email-check";
import type { EmailCheck } from "@/shared/api/generated/model";
import { EmailCheckBox } from "./EmailCheckBox";

vi.mock("@/shared/api/generated/email-check/email-check");
const who = vi.hoisted(() => ({ canLookUp: true }));
vi.mock("@/shared/session/canLookUp", () => ({ useCanLookUp: () => who.canLookUp }));

function show(check: EmailCheck, props: { sendable?: boolean; readOnly?: boolean } = {}) {
  const onChanged = vi.fn();
  const onSkipped = vi.fn();
  const { unmount } = render(<EmailCheckBox contactId="c1" check={check} sendable={props.sendable ?? true} readOnly={props.readOnly} onChanged={onChanged} onSkipped={onSkipped} />);
  return { onChanged, onSkipped, unmount };
}

afterEach(() => {
  vi.clearAllMocks();
  who.canLookUp = true;
});

describe("EmailCheckBox", () => {
  it("shows a rep the flag and the result but no Validate email, and they can still send anyway or skip", async () => {
    who.canLookUp = false;
    vi.mocked(api.sendToEmailAnyway).mockResolvedValue({ doubts: [], state: "moved", decision: "send_anyway" });
    const first = show({ doubts: ["It bounced before."], state: "none", can_check: true }, { sendable: false });
    expect(screen.getByText("Email may be wrong")).toBeTruthy();
    expect(screen.getByText("Campaigns won't send to it as it stands.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Validate email" })).toBeNull();
    first.unmount();
    const failed = show({ doubts: [], state: "failed", can_check: true });
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    failed.unmount();
    show({ doubts: ["They may have left."], state: "moved", note: "Now at Initech.", can_send_anyway: true }, { sendable: false });
    expect(screen.getByRole("button", { name: "Skip this person" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Send anyway" }));
    await waitFor(() => expect(api.sendToEmailAnyway).toHaveBeenCalledWith("c1"));
    expect(api.startEmailCheck).not.toHaveBeenCalled();
  });

  it("shows no flag on a good address, only the small link", () => {
    show({ doubts: [], state: "none", can_check: true });
    expect(screen.queryByText("Email may be wrong")).toBeNull();
    expect(screen.getByRole("button", { name: "Validate email" })).toBeTruthy();
  });

  it("flags a doubtful address with its reason and a button", async () => {
    vi.mocked(api.startEmailCheck).mockResolvedValue({ doubts: ["It bounced before."], state: "checking" });
    const { onChanged } = show({ doubts: ["It bounced before."], state: "none", can_check: true });
    expect(screen.getByText("Email may be wrong")).toBeTruthy();
    expect(screen.getByText("It bounced before.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Validate email" }));
    await waitFor(() => expect(api.startEmailCheck).toHaveBeenCalledWith("c1"));
    expect(await screen.findByText("Checking...")).toBeTruthy();
    expect(onChanged).toHaveBeenCalled();
  });

  it("clears to Email checked with the grade", () => {
    show({ doubts: [], state: "verified", grade: "A" });
    expect(screen.getByText("Email checked (grade A)")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("offers a different address, to use or to pass on", async () => {
    vi.mocked(api.takeSuggestedEmail).mockResolvedValue({ doubts: [], state: "verified", grade: "A" });
    show({ doubts: [], state: "different_email", suggested_email: "dana@acme.com", grade: "A" });
    expect(screen.getByText("dana@acme.com")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Keep the old one" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Use this one" }));
    expect(await screen.findByText("Email checked (grade A)")).toBeTruthy();
  });

  it("offers to skip someone who moved, or to send anyway", async () => {
    vi.mocked(api.skipMovedPerson).mockResolvedValue({ doubts: ["A check says they've moved."], state: "moved" });
    const { onSkipped } = show({ doubts: ["A check says they've moved."], state: "moved", note: "Now at Globex", can_send_anyway: true });
    expect(screen.getByText("Looks like they've moved: Now at Globex")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Send anyway" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Skip this person" }));
    await waitFor(() => expect(onSkipped).toHaveBeenCalled());
  });

  it("lets the rep decide when it couldn't confirm an address campaigns won't send to", () => {
    show({ doubts: ["It's graded C."], state: "unverified", can_send_anyway: true }, { sendable: false });
    expect(screen.getByText("Couldn't confirm this address.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Send anyway" })).toBeTruthy();
  });

  it("has nothing to decide when an address it couldn't confirm can already be sent to", () => {
    show({ doubts: [], state: "unverified", can_send_anyway: true });
    expect(screen.queryByRole("button", { name: "Send anyway" })).toBeNull();
  });

  it("never offers to send past a bounce", () => {
    show({ doubts: ["It bounced before."], state: "unverified", can_send_anyway: false }, { sendable: false });
    expect(screen.queryByRole("button", { name: "Send anyway" })).toBeNull();
  });

  it("has no daily limit: a flagged address can always be checked", () => {
    show({ doubts: ["It's a shared address, not a person's."], state: "none", can_check: true });
    expect(screen.getByRole("button", { name: "Validate email" })).toBeTruthy();
    expect(screen.queryByText(/used today's email checks/)).toBeNull();
  });

  it("offers another try after a check that didn't finish", () => {
    show({ doubts: [], state: "failed", can_check: true });
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("shows but doesn't offer anything to someone who can't change it", () => {
    show({ doubts: ["It bounced before."], state: "none", can_check: true }, { readOnly: true });
    expect(screen.getByText("Email may be wrong")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
