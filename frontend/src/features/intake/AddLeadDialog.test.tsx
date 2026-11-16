import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AddLeadDialog } from "./AddLeadDialog";

const api = vi.hoisted(() => ({ addLead: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ addLead: api.addLead }));

describe("AddLeadDialog", () => {
  it("needs only an email, then sends only what was typed", async () => {
    api.addLead.mockResolvedValue({ id: "l1", existing: false });
    const onDone = vi.fn();
    render(<AddLeadDialog onClose={vi.fn()} onDone={onDone} onExisting={vi.fn()} />);
    const add = screen.getByRole("button", { name: "Add lead" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText(/^Email/), "ada@x.example");
    expect(add.disabled).toBe(false);
    await userEvent.type(screen.getByLabelText("First name"), "Ada");
    await userEvent.type(screen.getByLabelText("LinkedIn URL"), "linkedin.com/in/ada");
    await userEvent.click(add);
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(api.addLead).toHaveBeenCalledWith(expect.objectContaining({ email: "ada@x.example", first_name: "Ada", linkedin_url: "linkedin.com/in/ada", company: null }));
  });

  it("offers Event as a type of lead", () => {
    render(<AddLeadDialog onClose={vi.fn()} onDone={vi.fn()} onExisting={vi.fn()} />);
    expect(screen.getByRole("option", { name: "Event" })).toBeInTheDocument();
  });

  it("sends the type and asset of an email-only content download", async () => {
    api.addLead.mockResolvedValue({ id: "l2", existing: false });
    render(<AddLeadDialog onClose={vi.fn()} onDone={vi.fn()} onExisting={vi.fn()} />);
    await userEvent.type(screen.getByLabelText(/^Email/), "reader@x.example");
    await userEvent.selectOptions(screen.getByLabelText("Type of lead"), "content_download");
    await userEvent.type(screen.getByLabelText("Asset"), "State of CX ebook");
    await userEvent.click(screen.getByRole("button", { name: "Add lead" }));
    await waitFor(() => expect(api.addLead).toHaveBeenCalled());
    expect(api.addLead).toHaveBeenLastCalledWith(expect.objectContaining({ email: "reader@x.example", lead_type: "content_download", asset: "State of CX ebook", first_name: null }));
  });

  it("shows the 8 attribution fields without opening anything", () => {
    render(<AddLeadDialog onClose={vi.fn()} onDone={vi.fn()} onExisting={vi.fn()} />);
    for (const label of ["Campaign", "Asset", "UTM source", "UTM medium", "UTM campaign", "UTM content", "UTM term", "Landing page URL"]) {
      expect(screen.getByLabelText(label)).toBeVisible();
    }
  });

  it("sends the attribution fields typed in the section", async () => {
    api.addLead.mockResolvedValue({ id: "l1", existing: false });
    render(<AddLeadDialog onClose={vi.fn()} onDone={vi.fn()} onExisting={vi.fn()} />);
    await userEvent.type(screen.getByLabelText(/^Email/), "ada@x.example");
    await userEvent.type(screen.getByLabelText("First name"), "Ada");
    await userEvent.type(screen.getByLabelText("UTM source"), "linkedin");
    await userEvent.type(screen.getByLabelText("Campaign"), "Q4 launch");
    await userEvent.click(screen.getByRole("button", { name: "Add lead" }));
    await waitFor(() => expect(api.addLead).toHaveBeenCalled());
    expect(api.addLead).toHaveBeenLastCalledWith(expect.objectContaining({ utm_source: "linkedin", campaign: "Q4 launch", utm_medium: null, asset: null }));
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
