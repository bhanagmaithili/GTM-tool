/**
 * Partner parity (bundle E3): the Sales-built Prospects features, on a /partners/... path. They are the same components, so these prove
 * the plain LinkedIn profile link, By account checkboxes and the Designation text filter work there, that a same-tab person link keeps the
 * person in Partnerships, and that the API calls the page makes carry X-Workspace: partner (and Sales calls carry none).
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PartnerPage, SalesPage } from "@/app/workspaceRoutes";
import type { ListProspectsParams, ProspectDetail, ProspectListItem } from "@/shared/api/generated/model";
import { apiFetch } from "@/shared/api/http";
import { setWorkingIn } from "@/shared/session/workspace";
import { TooltipProvider } from "@/shared/ui";
import { AccountGroups } from "./AccountGroups";
import { ProspectHeader } from "./ProspectHeader";
import { ProspectsPage } from "./ProspectsPage";
import { ReachCell } from "./ReachCell";

const listed = vi.fn();
const reach = vi.hoisted(() => ({ linkedin: vi.fn() }));

vi.mock("@/features/reach/reach", () => ({ useReach: () => ({ email: vi.fn(), linkedin: reach.linkedin }) }));
vi.mock("@/features/tags/TagsRow", () => ({ TagsRow: () => null }));
vi.mock("@/features/tags/TagFilter", () => ({ TagFilter: () => null }));
vi.mock("@/features/tags/tagNames", () => ({ tagNamesFor: async () => new Map() }));
vi.mock("@/features/zippy/AskZippy", () => ({ AskZippy: () => null }));
vi.mock("@/features/marketing/useChannels", () => ({ useChannelLabel: () => () => "", useMarketingChannels: () => [] }));
vi.mock("@/shared/api/generated/timeline/timeline", () => ({ useGetCampaignTimelineSummaries: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/prospects/prospects", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/prospects/prospects")>()),
  useListProspects: (params: ListProspectsParams) => {
    listed(params);
    return { isLoading: false, error: null, isPlaceholderData: false, data: { items: [], total: 0, limit: params.limit, offset: params.offset } };
  },
  useGetProspectSummary: () => ({ data: undefined }),
  useGetProspectOptions: () => ({ data: undefined }),
  useGetSearchTerms: () => ({ data: undefined }),
  listProspects: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 200, offset: 0 }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({
  useCan: () => false,
  useMe: () => ({ data: { id: "u1", name: "Shahruk", role: "ae", is_admin: false, capabilities: ["partner_workspace"], flags: [], workspaces: ["sales", "partner"] } }),
}));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => [fallback, () => undefined, true] }));

const person = (id: string, name: string, account: { id: string; name: string } | null, extra: Partial<ProspectListItem> = {}) =>
  ({ id, name, title: "VP", account, buying_role: null, campaign: null, call_disposition: null, last_touch_at: null, calls: 0, email: null, phone: null, do_not_contact: false, timezone: null, timezone_source: null, linkedin_url: "https://www.linkedin.com/in/dana", ...extra }) as unknown as ProspectListItem;

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

const wrap = (at: string, ui: React.ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );

beforeEach(() => {
  listed.mockClear();
  reach.linkedin.mockClear();
  window.history.pushState({}, "", "/partners/prospects");
});
afterEach(() => {
  window.history.pushState({}, "", "/");
  setWorkingIn(null as never);
});

describe("the plain LinkedIn profile link on a Partnerships page", () => {
  it("in the list is a link to the profile in a new tab, with no message box; none with no address or on Do not contact", () => {
    wrap("/partners/prospects", <ReachCell p={person("p1", "Pia Lee", null)} now={new Date()} />);
    const link = screen.getByRole("link", { name: "Open LinkedIn profile" });
    expect(link).toHaveAttribute("href", "https://www.linkedin.com/in/dana");
    expect(link).toHaveAttribute("target", "_blank");
    link.click();
    expect(reach.linkedin).not.toHaveBeenCalled();
  });

  it("is hidden with no address", () => {
    wrap("/partners/prospects", <ReachCell p={person("p1", "Pia Lee", null, { linkedin_url: null })} now={new Date()} />);
    expect(screen.queryByRole("link", { name: "Open LinkedIn profile" })).toBeNull();
  });

  const header = (extra: Partial<ProspectDetail> = {}) => (
    <ProspectHeader
      prospect={{ id: "p1", name: "Pia Lee", title: "Alliance lead", email: "pia@infosys.com", phone: null, do_not_contact: false, linkedin_url: "https://www.linkedin.com/in/pia-lee", account: { id: "a1", name: "Infosys" }, events: [], tags: [], ...extra } as unknown as ProspectDetail}
      options={undefined}
      canEdit
      canCall={false}
      canAskForContacts={false}
      back={{ to: "/partners/prospects", label: "Prospects" }}
      accountHref="/partners/accounts/a1"
      now={new Date()}
      onChangeStatus={vi.fn()}
      onAskForContacts={vi.fn()}
      onCall={vi.fn()}
      onTouch={vi.fn()}
      reviewer={false}
      onHistory={vi.fn()}
    />
  );

  it("in the person's header is the same plain link, and it opens no message box", () => {
    wrap("/partners/prospects/p1", header());
    const link = screen.getByRole("link", { name: "Open LinkedIn profile" });
    expect(link).toHaveAttribute("href", "https://www.linkedin.com/in/pia-lee");
    expect(link).toHaveAttribute("target", "_blank");
    link.click();
    expect(reach.linkedin).not.toHaveBeenCalled();
  });

  it("is not in the header for Do not contact", () => {
    wrap("/partners/prospects/p1", header({ do_not_contact: true }));
    expect(screen.queryByRole("link", { name: "Open LinkedIn profile" })).toBeNull();
  });
});

describe("By account on /partners/prospects", () => {
  const rows = [person("p1", "Ann", { id: "a1", name: "Infosys" }), person("p2", "Bob", { id: "a1", name: "Infosys" }), person("p3", "Cy", { id: "a2", name: "Wipro" })];

  it("has one box per person and one per account that ticks everyone there", async () => {
    const onChange = vi.fn();
    wrap("/partners/prospects", <AccountGroups rows={rows} options={undefined} now={new Date()} linkState={{}} selection={{ selected: new Set(["p3"]), onChange }} />);
    await userEvent.click(screen.getByRole("checkbox", { name: "Select everyone at Infosys" }));
    expect([...onChange.mock.calls[0][0]].sort()).toEqual(["p1", "p2", "p3"]);
    await userEvent.click(screen.getByRole("checkbox", { name: "Select Bob" }));
    expect([...onChange.mock.calls[1][0]].sort()).toEqual(["p2", "p3"]);
  });

  it("shows an account ticked when all its people are, and unticking clears just them", async () => {
    const onChange = vi.fn();
    wrap("/partners/prospects", <AccountGroups rows={rows} options={undefined} now={new Date()} linkState={{}} selection={{ selected: new Set(["p1", "p2", "p3"]), onChange }} />);
    expect(screen.getByRole("checkbox", { name: "Select everyone at Infosys" })).toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: "Select everyone at Infosys" }));
    expect([...onChange.mock.calls[0][0]]).toEqual(["p3"]);
  });

  it("keeps a person opened in the same tab inside Partnerships", async () => {
    window.history.pushState({}, "", "/partners/prospects");
    wrap(
      "/partners/prospects",
      <Routes>
        <Route path="partners/prospects" element={<PartnerPage><AccountGroups rows={rows} options={undefined} now={new Date()} linkState={{}} selection={{ selected: new Set(), onChange: vi.fn() }} /></PartnerPage>} />
        <Route path="partners/prospects/:id" element={<PartnerPage><Where /></PartnerPage>} />
        <Route path="prospects/:id" element={<SalesPage><Where /></SalesPage>} />
      </Routes>,
    );
    await userEvent.click(screen.getByRole("link", { name: /Ann/ }));
    expect(await screen.findByTestId("where")).toHaveTextContent("/partners/prospects/p1");
  });
});

describe("the Prospects page on /partners/prospects", () => {
  it("offers By account and the Designation filter, and asks for the typed words", async () => {
    wrap("/partners/prospects?dq=vice%20president", <ProspectsPage />);
    expect(screen.getByRole("radio", { name: "By account" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Designation contains vice president/ })).toBeInTheDocument();
    await waitFor(() => expect(listed).toHaveBeenLastCalledWith(expect.objectContaining({ designation_contains: "vice president" })));
  });

  it("types a new Designation and asks again with it", async () => {
    wrap("/partners/prospects", <ProspectsPage />);
    fireEvent.click(screen.getByRole("button", { name: /Designation/ }));
    const box = screen.getByRole("textbox", { name: "Designation contains" });
    fireEvent.change(box, { target: { value: "  director " } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(listed).toHaveBeenLastCalledWith(expect.objectContaining({ designation_contains: "director" })));
  });
});

describe("what the page sends", () => {
  const sent = async (path: string) => {
    window.history.pushState({}, "", path);
    const fetched = vi.fn().mockResolvedValue(new Response("[]", { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetched);
    await apiFetch("/api/v2/prospects?designation_contains=vice");
    vi.unstubAllGlobals();
    return (fetched.mock.calls[0][1].headers as Headers).get("X-Workspace");
  };

  it("carries X-Workspace: partner from a /partners/ page and nothing from a Sales page", async () => {
    expect(await sent("/partners/prospects")).toBe("partner");
    expect(await sent("/partners/prospects/p1")).toBe("partner");
    expect(await sent("/prospects")).toBeNull();
  });
});
