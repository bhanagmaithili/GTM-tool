import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { QuotaActivityList } from "./QuotaActivityList";

const wrap = (node: React.ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>{node}</TooltipProvider>
    </QueryClientProvider>,
  );

const lastUrl = () => {
  const calls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls;
  return calls[calls.length - 1]?.[0];
};

const respond = (body: unknown, status = 200) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } })));

afterEach(() => vi.unstubAllGlobals());

describe("the quota activity list", () => {
  it("heads the list with the total and shows each row's person, account, subject and outcome", async () => {
    respond({
      total: 201,
      all_total: 201,
      offset: 0,
      limit: 200,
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
    expect(screen.getByText("Showing 2 of 201")).toBeInTheDocument();
    expect(String((fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0])).toContain("/people/u1/activity-rows?kind=dials&period=quarter&on=2026-08-15");
  });

  it("says so when nothing is counted", async () => {
    respond({ total: 0, all_total: 0, offset: 0, limit: 200, items: [] });
    wrap(<QuotaActivityList userId="u1" kind="emails" period="month" />);
    expect(await screen.findByText("Emails sent: 0")).toBeInTheDocument();
    expect(screen.getByText("Nothing counted")).toBeInTheDocument();
  });
});

describe("searching and paging an activity list", () => {
  const line = (n: number) => ({ at: `2026-08-${String(10 - (n % 9)).padStart(2, "0")}T12:00:00`, channel: "email", kind: "instantly", person: `Person ${n}`, account: "Acme", subject: null, outcome: null });

  it("asks the server for the search, the channel and the page, and says how many match", async () => {
    respond({ total: 450, all_total: 800, offset: 0, limit: 200, items: Array.from({ length: 200 }, (_, n) => line(n)) });
    wrap(<QuotaActivityList userId="u1" kind="touches" period="month" />);
    expect(await screen.findByText("Showing 200 of 800")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search a person, company or text"), "acme");
    await userEvent.selectOptions(screen.getByLabelText("Channel"), "linkedin");
    await waitFor(() => expect(String(lastUrl())).toMatch(/q=acme.*channel=linkedin|channel=linkedin.*q=acme/));
    expect(await screen.findByText("450 of 800 match")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() => expect(String(lastUrl())).toContain("offset=200"));
  }, 20000);

  it("says nothing matches when the search finds nobody", async () => {
    respond({ total: 0, all_total: 800, offset: 0, limit: 200, items: [] });
    wrap(<QuotaActivityList userId="u1" kind="touches" period="month" />);
    expect(await screen.findByText("Nothing matches")).toBeInTheDocument();
  });

  it("says the owner once above a list whose rows share it, and names the page when there are more than 200", async () => {
    respond({
      total: 201,
      all_total: 201,
      offset: 0,
      limit: 200,
      items: [
        { at: "2026-08-10T12:00:00", channel: "email", kind: "send", person: "Pat Lee", account: "Acme", subject: "Re: MSA", text: "Thanks, signing Friday.\n\n--\nPat Lee\nVP", outcome: null, account_owner: "AE Ada, SDR Sam", why: "Account's SDR" },
        { at: "2026-08-09T09:30:00", channel: "email", kind: "send", person: "Sue Ray", account: "Beta", subject: "Hello", outcome: null, account_owner: "AE Ada, SDR Sam", why: "Account's SDR" },
      ],
    });
    wrap(<QuotaActivityList userId="u1" kind="emails" period="month" name="Sam" />);
    expect(await screen.findByText("Page 1 of 2: the pager below shows the rest")).toBeInTheDocument();
    expect(screen.getAllByText("All rows: Account owner: AE Ada, SDR Sam · Counts: Account's SDR")).toHaveLength(1);
    // The reply is cut at its signature, with a way back to the whole message.
    await userEvent.click(screen.getByText("Thanks, signing Friday."));
    expect(screen.getByText("Show the whole message")).toBeInTheDocument();
  });

  it("says the owner when it changes from the row above, not on every row, and offers the whole message without opening", async () => {
    const owner = (name: string) => ({ account_owner: name, why: "Account's SDR" });
    respond({
      total: 3, all_total: 3, offset: 0, limit: 200,
      items: [
        { at: "2026-08-10T12:00:00", channel: "email", kind: "send", person: "A", account: "One", subject: "Re: MSA", text: "Signing Friday.\n\nBest regards,\nPat\nVP", outcome: null, ...owner("AE Ada") },
        { at: "2026-08-09T12:00:00", channel: "email", kind: "send", person: "B", account: "Two", subject: "Hello", outcome: null, ...owner("AE Ada") },
        { at: "2026-08-08T12:00:00", channel: "email", kind: "send", person: "C", account: "Three", subject: "Hi", outcome: null, ...owner("AE Bo") },
      ],
    });
    wrap(<QuotaActivityList userId="u1" kind="emails" period="month" name="Sam" />);
    expect(await screen.findByText("Account owner: AE Ada · Counts: Account's SDR")).toBeInTheDocument();
    expect(screen.getAllByText(/Account owner: AE Ada/)).toHaveLength(1);
    // The second row says it shares the owner shown above instead of staying silent.
    expect(screen.getAllByText("Same owner as above")).toHaveLength(1);
    expect(screen.getAllByText(/Account owner: AE Bo/)).toHaveLength(1);
    // Cut at the sign-off, with the link there from the start (no click needed).
    expect(screen.getByText("Show the whole message")).toBeInTheDocument();
    expect(screen.queryByText(/VP/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByText("Show the whole message"));
    expect(screen.getByText(/VP/)).toBeInTheDocument();
  });

  it("says once in the header when every row shares the owner, and closes up blank lines in a short reply", async () => {
    const shared = { account_owner: "AE Ada, SDR Sam", why: "Account's SDR" };
    respond({
      total: 2, all_total: 2, offset: 0, limit: 200,
      items: [
        { at: "2026-08-10T12:00:00", channel: "email", kind: "send", person: "A", account: "One", subject: "Re: x", text: "no thanks\n\n\nShehzad Humayun\nCEO", outcome: null, ...shared },
        { at: "2026-08-09T12:00:00", channel: "email", kind: "send", person: "B", account: "Two", subject: "Hello", outcome: null, ...shared },
      ],
    });
    wrap(<QuotaActivityList userId="u1" kind="emails" period="month" name="Sam" />);
    expect(await screen.findByText("All rows: Account owner: AE Ada, SDR Sam · Counts: Account's SDR")).toBeInTheDocument();
    expect(screen.getByText("no thanks Shehzad Humayun CEO".replace(/ /g, " "), { exact: false, normalizer: (t) => t.replace(/\s+/g, " ") })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/no thanks\n\s*\n/);
  });
});
