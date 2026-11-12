import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AliasOptions } from "@/shared/api/generated/model";
import { AliasPicker } from "./AliasPicker";

const api = vi.hoisted(() => ({ status: { connected: true, email_address: "ada@beacon.li" } as { connected: boolean; email_address?: string }, options: null as unknown as AliasOptions, add: vi.fn(), connectUrl: vi.fn() }));
vi.mock("@/shared/api/legacyWork", () => ({ gmailStatus: () => Promise.resolve(api.status), gmailConnectUrl: api.connectUrl }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ getOutreachAliases: () => Promise.resolve(api.options), addOutreachAlias: api.add }));

const wrap = (children: ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>{children}</MemoryRouter>
  </QueryClientProvider>
);

describe("Use an alias of a mailbox I've connected", () => {
  beforeEach(() => {
    api.status = { connected: true, email_address: "ada@beacon.li" };
    api.add.mockReset();
    api.connectUrl.mockReset();
  });

  it("offers verified aliases in two clicks and greys the rest with the reason", async () => {
    api.options = { state: "ready", main_email: "ada@beacon.li", options: [{ address: "ada@beaconli.com", display_name: "Ada Rep", usable: true }, { address: "sales@beacon.li", usable: false, reason: "It's on beacon.li." }] };
    api.add.mockResolvedValue({ inboxes: [] });
    const onAdded = vi.fn();
    render(wrap(<AliasPicker blocked={null} onAdded={onAdded} />));
    fireEvent.click(await screen.findByRole("button", { name: /use an alias/i }));
    expect(await screen.findByText("It's on beacon.li.")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Use this alias" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Use this alias" }));
    await waitFor(() => expect(api.add).toHaveBeenCalledWith({ address: "ada@beaconli.com" }));
    expect(onAdded).toHaveBeenCalled();
  });

  it("asks an older consent to allow sending, rather than failing quietly", async () => {
    api.options = { state: "needs_consent", main_email: "ada@beacon.li", note: "Allow sending first." };
    render(wrap(<AliasPicker blocked={null} onAdded={vi.fn()} />));
    fireEvent.click(await screen.findByRole("button", { name: /use an alias/i }));
    expect(await screen.findByRole("button", { name: "Allow sending" })).toBeTruthy();
  });

  it("names the mailbox each alias belongs to when more than one mailbox was read", async () => {
    api.options = {
      state: "ready",
      main_email: "ada@beacon.li",
      mailboxes: ["ada@beacon.li", "ada@beaconli.com"],
      options: [{ address: "ada@beaconli.co", usable: true, through: "ada@beacon.li" }, { address: "ada.sales@beaconli.com", usable: true, through: "ada@beaconli.com" }],
    };
    render(wrap(<AliasPicker blocked={null} onAdded={vi.fn()} />));
    fireEvent.click(await screen.findByRole("button", { name: "Use an alias of a mailbox I've connected" }));
    expect(await screen.findByText("Alias of ada@beaconli.com")).toBeTruthy();
    expect(screen.getByText("Alias of ada@beacon.li")).toBeTruthy();
    expect(screen.getByText(/Aliases Gmail has for ada@beacon.li and ada@beaconli.com/)).toBeTruthy();
  });

  it("is offered to someone with an outreach inbox of their own and no mailbox in Connections", async () => {
    api.status = { connected: false };
    api.options = { state: "ready", main_email: "ada@beaconli.com", mailboxes: ["ada@beaconli.com"], options: [{ address: "ada.sales@beaconli.com", usable: true, through: "ada@beaconli.com" }] };
    render(wrap(<AliasPicker blocked={null} hasInbox onAdded={vi.fn()} />));
    fireEvent.click(await screen.findByRole("button", { name: /use an alias/i }));
    expect(await screen.findByText("ada.sales@beaconli.com")).toBeTruthy();
    expect(screen.queryByText(/^Alias of/)).toBeNull();
  });

  it("says to reconnect the main mailbox first when there's none", async () => {
    api.status = { connected: false };
    render(wrap(<AliasPicker blocked={null} onAdded={vi.fn()} />));
    expect(await screen.findByText(/reconnect your mailbox first/i)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /use an alias/i })).toBeNull();
  });
});
