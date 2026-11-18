import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { LeadFeedsTab } from "./LeadFeedsTab";

const api = vi.hoisted(() => ({ list: vi.fn(), change: vi.fn(), create: vi.fn(), script: vi.fn() }));
vi.mock("@/shared/api/generated/lead-feeds/lead-feeds", () => ({
  getListFeedsQueryKey: () => ["/api/v2/intake/feeds"],
  useListFeeds: () => api.list(),
  useChangeFeed: () => ({ mutate: api.change, isPending: false }),
  useCreateFeed: () => ({ mutate: api.create, isPending: false }),
  useFeedScriptText: () => api.script(),
}));

const feed = {
  id: "f1", name: "LinkedIn sheet", channel: "other:LinkedIn", key_id: "k1", key_name: "Sheet", key_prefix: "bk_abc", key_revoked: false, sheet_url: "https://docs.google.com/x", column_map: {}, form: "LI backup",
  dedupe: "id_else_email_date", retire_note: "When the API is live", enabled: true,
  health: { last_row_at: "2026-11-19T10:00:00Z", today: 3, last_7_days: 9, rejected_7_days: 1, rejected: [{ at: "2026-11-19T10:00:00Z", row_ref: "bad", reason: "bad isn't an email address." }] },
};
const data = { feeds: [feed], keys: [{ id: "k1", name: "Sheet", prefix: "bk_abc", revoked: false }], fields: ["email"] };
const wrap = () => render(<QueryClientProvider client={new QueryClient()}><LeadFeedsTab /></QueryClientProvider>);

describe("Lead feeds", () => {
  it("shows each feed's health with its rejected rows and the retire note", () => {
    api.list.mockReturnValue({ isPending: false, isError: false, data });
    wrap();
    expect(screen.getByText(/Today: 3. Last 7 days: 9, rejected 1/)).toBeInTheDocument();
    expect(screen.getByText(/bad isn't an email address/)).toBeInTheDocument();
    expect(screen.getByText("When the API is live")).toBeInTheDocument();
  });

  it("the switch turns a feed off", async () => {
    api.list.mockReturnValue({ isPending: false, isError: false, data });
    wrap();
    await userEvent.click(screen.getByRole("switch", { name: "LinkedIn sheet on or off" }));
    expect(api.change).toHaveBeenCalledWith({ feedId: "f1", data: { enabled: false } }, expect.anything());
  });

  it("Make the script shows the script text", async () => {
    api.list.mockReturnValue({ isPending: false, isError: false, data });
    api.script.mockReturnValue({ isPending: false, data: { filename: "x.gs", text: "var URL = 'https://gtm/api/v2/intake/feeds/f1/rows';" } });
    wrap();
    await userEvent.click(screen.getByRole("button", { name: "Make the script" }));
    expect(screen.getByLabelText("Apps Script")).toHaveTextContent("intake/feeds/f1/rows");
  });

  it("says so when there are no feeds", () => {
    api.list.mockReturnValue({ isPending: false, isError: false, data: { ...data, feeds: [] } });
    wrap();
    expect(screen.getByText("No lead feeds yet")).toBeInTheDocument();
  });
});
