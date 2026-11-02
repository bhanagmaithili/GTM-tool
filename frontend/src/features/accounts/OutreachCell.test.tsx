import { render as show, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { AccountListItem, AccountOutreach } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { OutreachCell } from "./OutreachCell";

const render = (element: ReactElement) => show(element, { wrapper: ({ children }) => <MemoryRouter><TooltipProvider>{children}</TooltipProvider></MemoryRouter> });
const account = (outreach: Partial<AccountOutreach> | null, last_touch_at: string | null = null) => ({ id: "a1", last_touch_at, outreach: outreach && { status: "on_time", total: 38, done: 33, late: 0, positive: 0, negative: 0, people: 0, reached: 0, late_detail: null, ...outreach } }) as unknown as AccountListItem;

describe("OutreachCell", () => {
  it("leads with on time, then the touches done", () => {
    render(<OutreachCell account={account({ positive: 2 })} />);

    expect(screen.getByRole("link")).toHaveTextContent(/On time\s*· 33 of 38\s*· 2 positive/);
    expect(screen.getByRole("link")).toHaveAttribute("href", "/accounts/a1?tab=prospects");
    expect(screen.getByText("On time")).toHaveClass("text-success");
  });

  it("says how many are late, in amber, and any negatives in red", () => {
    render(<OutreachCell account={account({ status: "late", late: 5, done: 12, negative: 1 })} />);

    expect(screen.getByText("5 late")).toHaveClass("text-warning");
    expect(screen.getByText(/1 negative/)).toHaveClass("text-danger");
  });

  it("leaves out answers nobody has given", () => {
    render(<OutreachCell account={account({ status: "not_started", done: 0, total: 30 })} />);

    expect(screen.getByRole("link")).toHaveTextContent(/Not started\s*· 0 of 30/);
    expect(screen.queryByText(/positive|negative/)).not.toBeInTheDocument();
  });

  it("with no campaign, says when it was last touched", () => {
    render(<OutreachCell account={account({ status: "none" })} />);
    expect(screen.getByText("No campaign · never touched")).toBeInTheDocument();
  });

  it("with no campaign, still says who's been reached and how they answered, and links to them", () => {
    render(<OutreachCell account={account({ status: "none", total: 0, done: 0, people: 73, reached: 62, positive: 11, negative: 20 }, "2026-10-30T00:00:00Z")} />);

    const link = screen.getByRole("link");
    expect(link).toHaveTextContent(/^No campaign\s*· .+ · 62 reached\s*· 11 positive\s*· 20 negative$/);
    expect(link).toHaveAttribute("href", "/accounts/a1?tab=prospects");
    expect(screen.getByText(/20 negative/)).toHaveClass("text-danger");
  });

  it("with no campaign and everyone reached quietly, says only that", () => {
    render(<OutreachCell account={account({ status: "none", total: 0, done: 0, people: 3, reached: 3 })} />);

    expect(screen.getByRole("link")).toHaveTextContent(/^No campaign\s*· 3 reached$/);
    expect(screen.queryByText(/positive|negative/)).not.toBeInTheDocument();
  });

  it("copes with an account the API says nothing about", () => {
    render(<OutreachCell account={account(null)} />);
    expect(screen.getByText("No campaign · never touched")).toBeInTheDocument();
  });
});
