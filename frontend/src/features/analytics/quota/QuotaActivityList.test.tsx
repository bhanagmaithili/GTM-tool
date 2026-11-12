import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { QuotaActivityList } from "./QuotaActivityList";

const wrap = (node: React.ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );

const respond = (body: unknown, status = 200) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } })));

afterEach(() => vi.unstubAllGlobals());

describe("the quota activity list", () => {
  it("heads the list with the total and shows each row's person, account, subject and outcome", async () => {
    respond({
      total: 201,
      items: [
        { at: "2026-08-10T12:00:00", channel: "call", kind: "call", person: "Pat Lee", account: "Acme", subject: null, outcome: "no_answer" },
        { at: "2026-08-09T09:30:00", channel: "email", kind: "instantly", person: "Pat Lee", account: "Acme", subject: "Hello again", outcome: null },
      ],
    });
    wrap(<QuotaActivityList userId="u1" kind="dials" period="quarter" on="2026-08-15" name="Bhavya" periodLabel="Q3 FY26" />);
    expect(await screen.findByText("Dials · Bhavya · Q3 FY26: 201")).toBeInTheDocument();
    expect(screen.getAllByText("Pat Lee · Acme")).toHaveLength(2);
    expect(screen.getByText("Hello again")).toBeInTheDocument();
    expect(screen.getByText("no answer")).toBeInTheDocument();
    expect(screen.getByText("Showing the latest 2 of 201.")).toBeInTheDocument();
    expect(String((fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0])).toContain("/people/u1/activity-rows?kind=dials&period=quarter&on=2026-08-15");
  });

  it("says so when nothing is counted", async () => {
    respond({ total: 0, items: [] });
    wrap(<QuotaActivityList userId="u1" kind="emails" period="month" />);
    expect(await screen.findByText("Emails sent: 0")).toBeInTheDocument();
    expect(screen.getByText("Nothing counted")).toBeInTheDocument();
  });
});
