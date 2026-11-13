import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { EditRecipients } from "./EditRecipients";

const found = vi.hoisted(() => ({
  data: undefined as unknown,
  isError: false,
}));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  useGetDealDraftRecipients: () => found,
}));

const people = {
  options: [
    {
      name: "Dana Lee",
      email: "dana@acme.example",
      role: "champion",
      source: "deal",
      attended: true,
      selectable: true,
      reason: null,
    },
    {
      name: "Guest Person",
      email: "guest@other.example",
      role: null,
      source: "invite",
      attended: true,
      selectable: true,
      reason: null,
    },
    {
      name: "Sam Out",
      email: "sam@acme.example",
      role: null,
      source: "deal",
      attended: false,
      selectable: true,
      reason: null,
      unsubscribed: true,
    },
    {
      name: "Noel Mail",
      email: null,
      role: null,
      source: "deal",
      attended: false,
      selectable: false,
      reason: "No email address on file.",
    },
    {
      name: "Dee Enn",
      email: "dnc@acme.example",
      role: null,
      source: "deal",
      attended: false,
      selectable: false,
      reason: "Has asked not to be contacted.",
    },
  ],
  attendees: ["dana@acme.example", "guest@other.example"],
};

function Harness({
  seen,
}: {
  seen: (value: { to: string[]; cc: string[] }) => void;
}) {
  const [value, setValue] = useState({
    to: ["dana@acme.example"],
    cc: [] as string[],
  });
  return (
    <TooltipProvider>
      <EditRecipients
        draftId="d1"
        to={value.to}
        cc={value.cc}
        onChange={(next) => {
          setValue(next);
          seen(next);
        }}
      />
    </TooltipProvider>
  );
}

describe("editing who an email goes to", () => {
  beforeEach(() => {
    found.data = people;
    found.isError = false;
  });

  it("shows To and Copy as chips that can be removed, and adds a typed address", () => {
    const seen = vi.fn();
    render(<Harness seen={seen} />);
    fireEvent.change(screen.getByLabelText("Add an address to Copy"), {
      target: { value: "Boss@Acme.example," },
    });
    fireEvent.keyDown(screen.getByLabelText("Add an address to Copy"), {
      key: "Enter",
    });
    expect(seen).toHaveBeenLastCalledWith({
      to: ["dana@acme.example"],
      cc: ["boss@acme.example"],
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Remove dana@acme.example from To" }),
    );
    expect(seen).toHaveBeenLastCalledWith({
      to: [],
      cc: ["boss@acme.example"],
    });
  });

  it("lists the people on the deal, ticks add them, and those who can't be written to are disabled with the reason", async () => {
    const seen = vi.fn();
    render(<Harness seen={seen} />);
    fireEvent.click(
      screen.getAllByRole("button", { name: /People on this deal/ })[1],
    );
    const guest = await screen.findByRole("checkbox", { name: "Guest Person" });
    fireEvent.click(guest);
    expect(seen).toHaveBeenLastCalledWith({
      to: ["dana@acme.example"],
      cc: ["guest@other.example"],
    });
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Noel Mail (No email address on file.)",
        }) as HTMLInputElement
      ).disabled,
    ).toBe(true);
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Dee Enn (Has asked not to be contacted.)",
        }) as HTMLInputElement
      ).disabled,
    ).toBe(true);
    expect(screen.getAllByText("was in the meeting").length).toBe(2);
  });

  it("marks someone who unsubscribed from outreach, in the list and on the chip, and still lets them be picked", async () => {
    const seen = vi.fn();
    render(<Harness seen={seen} />);
    fireEvent.click(
      screen.getAllByRole("button", { name: /People on this deal/ })[1],
    );
    expect(
      await screen.findByText("Unsubscribed from outreach"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Sam Out" }));
    expect(seen).toHaveBeenLastCalledWith({
      to: ["dana@acme.example"],
      cc: ["sam@acme.example"],
    });
    expect(screen.getAllByText("Unsubscribed from outreach").length).toBe(2); // the list row and the chip
  });

  it("copies everyone who was in the meeting in one click, leaving out who is already on a line", () => {
    const seen = vi.fn();
    render(<Harness seen={seen} />);
    fireEvent.click(
      screen.getByRole("button", {
        name: /Copy everyone who was in the meeting \(1\)/,
      }),
    );
    expect(seen).toHaveBeenLastCalledWith({
      to: ["dana@acme.example"],
      cc: ["guest@other.example"],
    });
    expect(screen.queryByRole("button", { name: /Copy everyone/ })).toBeNull();
  });

  it("still lets addresses be typed when the list does not load", () => {
    found.data = undefined;
    found.isError = true;
    render(<Harness seen={vi.fn()} />);
    expect(
      screen.getByText(/You can still type addresses/),
    ).toBeInTheDocument();
  });
});
