import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AddLeadDialog } from "./AddLeadDialog";

const api = vi.hoisted(() => ({ addLead: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ addLead: api.addLead }));

describe("AddLeadDialog", () => {
  it("needs an email and a name, then sends only what was typed", async () => {
    api.addLead.mockResolvedValue({ id: "l1", existing: false });
    const onDone = vi.fn();
    render(<AddLeadDialog onClose={vi.fn()} onDone={onDone} onExisting={vi.fn()} />);
    const add = screen.getByRole("button", { name: "Add lead" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText(/^Email/), "ada@x.example");
    expect(add.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText("First name"), "Ada");
    await userEvent.type(screen.getByLabelText("LinkedIn URL"), "linkedin.com/in/ada");
    await userEvent.click(add);
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(api.addLead).toHaveBeenCalledWith(expect.objectContaining({ email: "ada@x.example", first_name: "Ada", linkedin_url: "linkedin.com/in/ada", company: null }));
  });

  it("opens the existing lead when that person is already in the inbox", async () => {
    api.addLead.mockResolvedValue({ id: "l1", existing: true, status: "rejected" });
    const onExisting = vi.fn();
    const onDone = vi.fn();
    render(<AddLeadDialog onClose={vi.fn()} onDone={onDone} onExisting={onExisting} />);
    await userEvent.type(screen.getByLabelText(/^Email/), "ada@x.example");
    await userEvent.type(screen.getByLabelText("First name"), "Ada");
    await userEvent.click(screen.getByRole("button", { name: "Add lead" }));
    await waitFor(() => expect(onExisting).toHaveBeenCalledWith({ email: "ada@x.example", status: "rejected" }));
    expect(onDone).not.toHaveBeenCalled();
  });
});
