import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AccountPagesPage from "./AccountPagesPage";

const api = vi.hoisted(() => ({ list: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({ useListAccountPages: () => api.list() }));

const row = { piece_id: "p1", title: "Acme and Beacon", status: "approved", account_id: "a1", account_name: "Acme Corp", has_text: true, framer_state: "staged", framer_item_id: "it1", framer_link: "https://framer.com/projects/x", note: null };
const show = () => render(<MemoryRouter><AccountPagesPage /></MemoryRouter>);

describe("AccountPagesPage", () => {
  beforeEach(() => api.list.mockReset());

  it("shows the account, the review status and what Framer holds, with a link to the draft and no publish button", () => {
    api.list.mockReturnValue({ data: [row], isLoading: false, isError: false });
    show();
    expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText("A draft in Framer")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open the draft/ })).toHaveAttribute("href", "https://framer.com/projects/x");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("says plainly when a page has no account, was not sent, or there are none", () => {
    api.list.mockReturnValue({ data: [{ ...row, account_name: null, framer_state: null, framer_link: null, has_text: false }], isLoading: false, isError: false });
    show();
    expect(screen.getByText("No account linked")).toBeInTheDocument();
    expect(screen.getByText("Not sent to Framer")).toBeInTheDocument();
    api.list.mockReturnValue({ data: [], isLoading: false, isError: false });
    show();
    expect(screen.getByText("No account pages yet")).toBeInTheDocument();
  });
});
