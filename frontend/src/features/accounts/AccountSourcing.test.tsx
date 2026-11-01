import { fireEvent, render as show, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { AccountSourcing } from "./AccountSourcing";

const render = (element: ReactElement) => show(element, { wrapper: TooltipProvider });

let result: { isLoading: boolean; data: unknown } = { isLoading: false, data: null };

vi.mock("@/shared/api/generated/accounts/accounts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/accounts/accounts")>()),
  useGetAccountSourcing: () => result,
}));
vi.mock("@/features/sourcing/EvidenceDetails", () => ({ EvidenceDetails: () => <p>All the evidence</p> }));

const found = { verdict: "Target", tier: "A", icp_fit: 8, motion: "M1", lead_package: "P1", reason: "Fits the bar", icp_why: "Complex rollouts", intent_why: "Hiring PS" };

describe("AccountSourcing", () => {
  beforeEach(() => {
    result = { isLoading: false, data: null };
  });

  it("stays out of the way when Sourcing 1 hasn't researched the account", () => {
    const { container } = render(<AccountSourcing accountId="a1" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the verdict and why, with the evidence one click away", () => {
    result = { isLoading: false, data: found };
    render(<AccountSourcing accountId="a1" />);

    expect(screen.getByText("Target")).toBeInTheDocument();
    expect(screen.getByText("Tier A")).toBeInTheDocument();
    expect(screen.getByText("Fit 8/10")).toBeInTheDocument();
    expect(screen.getByText("Complex rollouts")).toBeInTheDocument();
    expect(screen.queryByText("All the evidence")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Full evidence/ }));
    expect(screen.getByText("All the evidence")).toBeInTheDocument();
  });
});
