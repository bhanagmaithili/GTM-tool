import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ignoreMeeting, stopIgnoringMeeting } from "@/shared/api/generated/meetings/meetings";
import type { MeetingHidden } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { HiddenTag, IgnoreMeeting, StopIgnoring } from "./IgnoreMeeting";
import { canIgnore, needsAccount } from "./meetingHidden";

vi.mock("@/shared/api/generated/meetings/meetings", async (original) => ({
  ...(await original<object>()),
  ignoreMeeting: vi.fn(() => Promise.resolve({ kind: "ignored" })),
  stopIgnoringMeeting: vi.fn(() => Promise.resolve()),
}));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
const hidden = (fields: Partial<MeetingHidden>) => ({ kind: "ignored", until: null, by: null, at: null, just_this_one: false, ...fields }) as MeetingHidden;

describe("ignoring a meeting", () => {
  beforeEach(() => vi.clearAllMocks());

  it.each([
    ["Just this one", "one"],
    ["All repeats for 30 days", "days_30"],
    ["All repeats for 60 days", "days_60"],
    ["All repeats, forever", "forever"],
  ])("%s asks for %s", async (label, span) => {
    wrap(<IgnoreMeeting meetingId="m1" />);
    await userEvent.click(screen.getByRole("button", { name: /Ignore/ }));
    await userEvent.click(await screen.findByRole("menuitem", { name: label }));
    await waitFor(() => expect(ignoreMeeting).toHaveBeenCalledWith("m1", { span }));
  });

  it("brings one back", async () => {
    wrap(<StopIgnoring meetingId="m1" />);
    await userEvent.click(screen.getByRole("button", { name: /Stop ignoring/ }));
    await waitFor(() => expect(stopIgnoringMeeting).toHaveBeenCalledWith("m1"));
  });

  it("says why it's left out", () => {
    const { rerender } = render(<HiddenTag hidden={hidden({ kind: "customer" })} />, { wrapper: TooltipProvider });
    expect(screen.getByText("Customer call")).toBeInTheDocument();
    rerender(<HiddenTag hidden={hidden({})} />);
    expect(screen.getByText("Ignored for good")).toBeInTheDocument();
    rerender(<HiddenTag hidden={hidden({ just_this_one: true })} />);
    expect(screen.getByText("Ignored")).toBeInTheDocument();
    rerender(<HiddenTag hidden={hidden({ until: "2026-12-01T12:00:00Z" })} />);
    expect(screen.getByText(/^Ignored until /)).toBeInTheDocument();
  });
});

describe("what's left out of the work", () => {
  it("names each reason", () => {
    const { rerender } = render(<HiddenTag hidden={hidden({ kind: "no_account" })} />, { wrapper: TooltipProvider });
    expect(screen.getByText("Needs an account")).toBeInTheDocument();
    rerender(<HiddenTag hidden={hidden({ kind: "many_companies" })} />);
    expect(screen.getByText("Several companies")).toBeInTheDocument();
    rerender(<HiddenTag hidden={hidden({ kind: "internal" })} />);
    expect(screen.getByText("Internal")).toBeInTheDocument();
  });

  it("lets someone ignore what still needs an account, but not a customer's or an internal call", () => {
    expect(canIgnore(null)).toBe(true);
    expect(canIgnore(hidden({ kind: "no_account" }))).toBe(true);
    expect(canIgnore(hidden({ kind: "many_companies" }))).toBe(true);
    expect(canIgnore(hidden({ kind: "customer" }))).toBe(false);
    expect(canIgnore(hidden({ kind: "internal" }))).toBe(false);
    expect(canIgnore(hidden({ kind: "ignored" }))).toBe(false);
    expect(needsAccount(hidden({ kind: "no_account" }))).toBe(true);
    expect(needsAccount(hidden({ kind: "customer" }))).toBe(false);
  });
});
