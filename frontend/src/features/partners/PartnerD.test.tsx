import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import PartnerAccountsPage from "./PartnerAccountsPage";
import { PartnerMyNumbers } from "./PartnerMyNumbers";
import { PartnerTagBar } from "./PartnerTagBar";

const api = vi.hoisted(() => ({ list: vi.fn(), terms: vi.fn(), mine: vi.fn(), picker: vi.fn() }));
const row = { id: "c1", name: "Coupa", domain: "coupa.example", ae: null, sdr: null, partner_types: [], tier: null, motion: null, platforms: [], source: null, status: null, partner_deals: 0, last_touch_at: null };

vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  useListPartnerAccounts: (params: unknown) => {
    api.list(params);
    return { data: { items: [row], total: 1 }, isLoading: false, error: null, refetch: vi.fn() };
  },
  usePartnerTeam: () => ({ data: [] }),
  usePartnerSearchTerms: (params: unknown, options: unknown) => {
    api.terms(params, options);
    return { data: [{ term: "Coupa", accounts: 1 }, { term: "Nothing Co", accounts: 0 }] };
  },
}));
vi.mock("./usePartnerTags", async (load) => ({ ...(await load<object>()), usePartnerTags: () => ({ partner_type: [], platforms: [], tier: [], motion: [], source: [] }) }));
vi.mock("./PartnerBulkBar", () => ({ PartnerBulkBar: () => null }));
vi.mock("./PartnerAccountsActions", () => ({ PartnerAccountsActions: () => null }));
vi.mock("@/shared/session/me", async (load) => ({ ...(await load<object>()), useCan: () => false }));
vi.mock("@/features/tags/TagFilter", () => ({ TagFilter: ({ onChange }: { onChange: (v: string[]) => void }) => <button onClick={() => onChange(["t1"])}>Tag filter</button> }));
vi.mock("@/features/tags/TagPicker", () => ({ TagPicker: (props: unknown) => { api.picker(props); return <span>tag picker</span>; } }));
vi.mock("@/features/analytics/campaigns/CampaignsTab", () => ({ CampaignsTab: () => <p>campaign funnel</p> }));
vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsPartnersMine: () => ({ data: api.mine(), isLoading: false, error: null, isPlaceholderData: false }),
  useGetAnalyticsTeamActivity: () => ({ data: undefined, isLoading: false, isError: false }),
  useGetAnalyticsMineActivity: () => ({ data: { total: 1, all_total: 1, offset: 0, limit: 200, items: [{ at: "2026-11-10T10:00:00", channel: "call", kind: "call", person: "Pat Lee", account: "Coupa", outcome: "connected" }] }, isLoading: false, isError: false }),
}));

const lastParams = () => api.list.mock.calls[api.list.mock.calls.length - 1][0] as Record<string, unknown>;
const page = () => render(<MemoryRouter><TooltipProvider><PartnerAccountsPage /></TooltipProvider></MemoryRouter>);

describe("Partnerships accounts: tag, industry, designation and pasted-list search", () => {
  beforeEach(() => Object.values(api).forEach((fn) => fn.mockClear()));

  it("sends the rep tag, Industry and Designation filters, and nothing extra when they are off", () => {
    page();
    expect(lastParams().tag).toBeUndefined();
    expect(lastParams().industry_contains).toBeUndefined();
    expect(lastParams().designation_contains).toBeUndefined();
    expect(lastParams().exact).toBeUndefined();
    fireEvent.click(screen.getByText("Tag filter"));
    expect(lastParams().tag).toEqual(["t1"]);
    expect(screen.getByRole("button", { name: /Industry/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Designation/ })).toBeTruthy();
  });

  it("a pasted list is matched exactly, flags the name that found nothing, and the broad switch turns exact off", () => {
    page();
    fireEvent.change(screen.getByLabelText("Find a partner"), { target: { value: "Coupa, Nothing Co" } });
    expect(lastParams()).toMatchObject({ q: "Coupa, Nothing Co", exact: true });
    expect(screen.getAllByText(/not found/i).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByLabelText("Match names exactly"));
    expect(lastParams().exact).toBeUndefined();
  });

  it("one name is the plain search, not an exact list", () => {
    page();
    fireEvent.change(screen.getByLabelText("Find a partner"), { target: { value: "Coupa" } });
    expect(lastParams()).toMatchObject({ q: "Coupa" });
    expect(lastParams().exact).toBeUndefined();
  });

  it("the tag bar offers the tag picker on exactly the ticked accounts, and nothing when none are ticked", () => {
    const { container } = render(<PartnerTagBar ids={[]} />);
    expect(container.firstChild).toBeNull();
    render(<PartnerTagBar ids={["a", "b"]} />);
    expect(screen.getByText("2 ticked")).toBeTruthy();
    expect(api.picker).toHaveBeenCalledWith(expect.objectContaining({ bulk: true, targets: { account_ids: ["a", "b"] } }));
  });
});

describe("Partner My numbers", () => {
  const body = {
    role: "ae", accounts: 4, accounts_with_deal: 1, people: 9, people_mailable: 7, people_verified: 5, people_phone: 3,
    activity: { reached: 6, responded: 2, positive: 1, negative: 0, calls: 8, connected: 3, emails: 11, linkedin: 4, accepted: 1, meetings_booked: 2, meetings_held: 1 },
    milestones: [{ key: "first_meeting", label: "Meeting done", reached: 2 }],
    deals: [{ stage: "p_first_meeting_scheduled", label: "MEETING SCHEDULED", deals: 3, value: "0" }],
    waiting: [{ key: "drafts", text: "2 campaign drafts to approve", count: 2, to: "/partners/review-send" }],
  };
  beforeEach(() => api.mine.mockReturnValue(body));

  it("shows the activity tiles with LinkedIn, the outreach funnel, partner stages and what waits, with no target", () => {
    render(<MemoryRouter><TooltipProvider><PartnerMyNumbers /></TooltipProvider></MemoryRouter>);
    for (const label of ["People reached", "Calls", "Emails", "LinkedIn", "Responded", "Meetings booked", "Meetings held"]) expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    expect(screen.getByText("2 answered: 1 positive, 0 negative, 1 other")).toBeTruthy();
    expect(screen.getByText("campaign funnel")).toBeTruthy();
    expect(screen.getByText("Meeting scheduled")).toBeTruthy();
    expect(screen.getByText("Meeting done")).toBeTruthy();
    expect(screen.getByRole("link", { name: /2 campaign drafts to approve/ }).getAttribute("href")).toBe("/partners/review-send");
    expect(screen.queryByText(/target/i, { selector: "span,div" })).toBeNull();
  });

  it("opens the Calls list and the Responded panel from a click on the card's own '>' glyph, as the Sales pages do", async () => {
    render(<MemoryRouter><TooltipProvider><PartnerMyNumbers /></TooltipProvider></MemoryRouter>);
    const glyph = (label: string) => (screen.getByText(label, { selector: "span.truncate" }).closest("div") as HTMLElement).querySelector("svg") as SVGElement;
    await userEvent.click(glyph("Calls"));
    expect(await screen.findByText("Calls · You: 1")).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(glyph("Responded"));
    expect(await screen.findByText(/^Everyone who answered · You/)).toBeTruthy();
  });
});
