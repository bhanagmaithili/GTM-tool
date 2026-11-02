import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FirstSteps } from "./FirstSteps";

const state = { mailboxes: { state: "none" }, inboxes: { domains: ["beaconli.example", "beaconai.example"], inboxes: [] as { owner: { id: string } }[] } };

vi.mock("@/shared/api/generated/mailboxes/mailboxes", () => ({ useGetMyMailboxes: () => ({ data: state.mailboxes }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ useGetOutreachInboxes: () => ({ data: state.inboxes }) }));

function show(runsCampaigns = true) {
  return render(
    <MemoryRouter>
      <FirstSteps meId="me" runsCampaigns={runsCampaigns} />
    </MemoryRouter>,
  );
}

describe("FirstSteps", () => {
  beforeEach(() => {
    state.mailboxes = { state: "none" };
    state.inboxes.inboxes = [];
  });

  it("asks for Gmail first, then the outreach inboxes, naming their domains", () => {
    show();
    const steps = screen.getAllByRole("listitem");
    expect(steps[0]).toHaveTextContent("Connect your beacon.li Gmail");
    expect(steps[1]).toHaveTextContent("Connect your outreach inboxes");
    expect(steps[1]).toHaveTextContent("beaconli.example or beaconai.example");
  });

  it("only asks someone who doesn't run campaigns for Gmail", () => {
    show(false);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  it("marks Gmail done and keeps asking for the inboxes", () => {
    state.mailboxes = { state: "ok" };
    show();
    expect(screen.getAllByRole("link", { name: "Connect" })).toHaveLength(1);
  });

  it("goes away once both are connected, whoever else's inbox is listed", () => {
    state.mailboxes = { state: "ok" };
    state.inboxes.inboxes = [{ owner: { id: "someone-else" } }];
    const first = show();
    expect(screen.getByText("Connect your outreach inboxes")).toBeInTheDocument();
    first.unmount();
    state.inboxes.inboxes = [{ owner: { id: "me" } }];
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
  });
});
