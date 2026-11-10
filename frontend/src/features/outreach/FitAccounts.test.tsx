import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { FitAccountView } from "@/shared/api/generated/model";
import { FitAccounts } from "./FitAccounts";

vi.mock("./PauseDialogs", () => ({ PauseCampaignDialog: ({ target }: { target: { companyId: string; name: string } }) => <p>Pausing {target.name}</p> }));

const account = (fields: Partial<FitAccountView> = {}): FitAccountView => ({ company_id: "a1", company_name: "Fit Co", why: "Fit Co is marked Not a fit.", people: 3, steps_waiting: 5, ...fields });

const show = (accounts: FitAccountView[]) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <FitAccounts accounts={accounts} onChanged={vi.fn()} />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("Not a fit accounts with a campaign still running", () => {
  it("shows nothing when there are none", () => {
    const { container } = show([]);
    expect(container).toBeEmptyDOMElement();
  });

  it("is one card for the account, however many people and steps", () => {
    show([account()]);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Fit Co is marked Not a fit." })).toHaveAttribute("href", "/accounts/a1");
    expect(screen.getByText(/3 people are still in a campaign there, 5 steps are held/)).toBeInTheDocument();
  });

  it("pauses the whole account from the card", () => {
    show([account()]);
    fireEvent.click(screen.getByRole("button", { name: /Pause account/ }));
    expect(screen.getByText("Pausing Fit Co")).toBeInTheDocument();
  });
});
