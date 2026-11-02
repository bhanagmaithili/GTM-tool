import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";

import type { AccountDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountBrief } from "./AccountBrief";

vi.mock("../AccountResearch", () => ({ AccountResearch: () => null }));

const show = (element: ReactElement) => render(element, { wrapper: ({ children }) => <TooltipProvider>{children}</TooltipProvider> });
const account = (patch: Partial<AccountDetail> = {}) => ({ id: "a1", name: "Acme", account_thesis: null, why_now: null, beacon_angle: null, outbound_summary: null, rep_feedback: null, description: null, provenance: {}, ...patch }) as AccountDetail;

describe("AccountBrief", () => {
  it("says once that older research may be out of date, not on every field", () => {
    show(<AccountBrief account={account({ account_thesis: "Fits", why_now: "Hiring" })} canEdit={false} canAct={false} save={vi.fn()} />);

    expect(screen.getAllByText(/Older research/)).toHaveLength(1);
  });

  it("leaves that out when a person typed it", () => {
    const provenance = { account_thesis: { source: "manual", at: null } };
    show(<AccountBrief account={account({ account_thesis: "Fits", provenance })} canEdit={false} canAct={false} save={vi.fn()} />);

    expect(screen.queryByText(/Older research/)).not.toBeInTheDocument();
  });

  it("hides empty fields from a reader", () => {
    show(<AccountBrief account={account({ account_thesis: "Fits" })} canEdit={false} canAct={false} save={vi.fn()} />);

    expect(screen.getByText("Thesis")).toBeInTheDocument();
    expect(screen.queryByText("Why now")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add / })).not.toBeInTheDocument();
  });

  it("offers an editor one link per empty field", () => {
    show(<AccountBrief account={account({ account_thesis: "Fits" })} canEdit canAct={false} save={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Add why now" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add thesis" })).not.toBeInTheDocument();
  });

  it("says when nothing has been written", () => {
    show(<AccountBrief account={account()} canEdit={false} canAct={false} save={vi.fn()} />);

    expect(screen.getByText("Nothing written yet.")).toBeInTheDocument();
  });
});
