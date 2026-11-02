import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Card } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ActionCard } from "./ActionCard";

const gmailStatus = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/legacyWork", async (original) => ({ ...(await original<typeof import("@/shared/api/legacyWork")>()), gmailStatus }));
vi.mock("./apply", () => ({ applyCard: vi.fn(), touched: () => [] }));
vi.mock("@/shared/api/generated/assistant/assistant", () => ({ decideZippyAction: vi.fn() }));

const card = (fields: Partial<Card> = {}): Card => ({ id: "c1", kind: "email", title: "Email Ana", lines: [], payload: { to: "ana@acme.example", subject: "Hello", body: "Hi Ana" }, status: "pending", ...fields });

function show(found: Card) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ActionCard card={found} onDecided={vi.fn()} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("the sender on Zippy's email card", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows the rep's own address", async () => {
    gmailStatus.mockResolvedValue({ connected: true, email_address: "ada@beacon.li", has_send_scope: true });
    show(card());
    expect(await screen.findByText("ada@beacon.li")).toBeInTheDocument();
    expect(screen.getByText("Sending from")).toBeInTheDocument();
    expect(screen.getByText("Own email")).toBeInTheDocument();
  });

  it("says so when there's no Gmail to send from", async () => {
    gmailStatus.mockResolvedValue({ connected: false });
    show(card());
    expect(await screen.findByText("no address yet")).toBeInTheDocument();
    expect(screen.getByText("Your Gmail isn't connected.")).toBeInTheDocument();
  });

  it("isn't on a card that isn't an email", () => {
    show(card({ kind: "task", title: "Call Ana" }));
    expect(screen.queryByText("Sending from")).toBeNull();
    expect(gmailStatus).not.toHaveBeenCalled();
  });
});
