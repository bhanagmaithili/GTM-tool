import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PersonPicker } from "./person-picker";

const TEAM = [
  { id: "1", name: "Sarthak Aitha", role: "superadmin" },
  { id: "2", name: "Annie Gupta", role: "admin" },
  { id: "3", name: "Bhavya Mukkera", role: "ae" },
  { id: "4", name: "Jacob Raudy", role: "sdr" },
  { id: "5", name: "Agency", role: "agency" },
  { id: "6", name: "Raghav Iyer", role: "marketing" },
  { id: "7", name: "Service account", role: "" },
];

describe("PersonPicker", () => {
  it("offers only people the CRM lets own a record", () => {
    render(<PersonPicker people={TEAM} onPick={vi.fn()} />);
    for (const name of ["Sarthak Aitha", "Annie Gupta", "Bhavya Mukkera", "Jacob Raudy", "Agency"]) expect(screen.getByText(name)).toBeInTheDocument();
    // The server refuses these as an AE or SDR ("not an assignable team member").
    expect(screen.queryByText("Raghav Iyer")).not.toBeInTheDocument();
    expect(screen.queryByText("Service account")).not.toBeInTheDocument();
  });

  it("never offers an SDR as an AE, and offers AEs as an SDR", () => {
    const { unmount } = render(<PersonPicker people={TEAM} preferRole="ae" onPick={vi.fn()} />);
    expect(screen.queryByText("Jacob Raudy")).not.toBeInTheDocument();
    expect(screen.getByText("Bhavya Mukkera")).toBeInTheDocument();
    unmount();
    render(<PersonPicker people={TEAM} preferRole="sdr" onPick={vi.fn()} />);
    expect(screen.getByText("Jacob Raudy")).toBeInTheDocument();
    expect(screen.getByText("Bhavya Mukkera")).toBeInTheDocument();
  });

  it("lists the people who work in Partnerships first when asked, then the rest by role", () => {
    const team = [{ id: "1", name: "Bhavya", role: "ae" }, { id: "2", name: "Shahrukh", role: "ae", partner: true }, { id: "3", name: "Anandraj", role: "ae", partner: true }, { id: "4", name: "Annie", role: "admin" }];
    render(<PersonPicker people={team} preferRole="ae" partnerFirst onPick={vi.fn()} />);
    expect(screen.getAllByText(/^(Shahrukh|Anandraj|Bhavya|Annie)$/).map((node) => node.textContent)).toEqual(["Shahrukh", "Anandraj", "Bhavya", "Annie"]);
  });

  it("lists only the people who work in Partnerships, and admins, when a partner account is being given an AE", () => {
    const team = [{ id: "1", name: "Bhavya", role: "ae" }, { id: "2", name: "Shahrukh", role: "ae", partner: true }, { id: "4", name: "Annie", role: "admin" }];
    render(<PersonPicker people={team} preferRole="ae" partnerOnly onPick={vi.fn()} />);
    expect(screen.queryByText("Bhavya")).not.toBeInTheDocument();
    expect(screen.getByText("Shahrukh")).toBeInTheDocument();
    expect(screen.getByText("Annie")).toBeInTheDocument();
  });

  it("keeps a demo list given without roles", () => {
    render(<PersonPicker people={[{ id: "1", name: "Ada" }]} onPick={vi.fn()} />);
    expect(screen.getByText("Ada")).toBeInTheDocument();
  });
});
