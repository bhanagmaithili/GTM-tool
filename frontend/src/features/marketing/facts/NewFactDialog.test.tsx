import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { NewFactDialog } from "./NewFactDialog";

const api = vi.hoisted(() => ({ create: vi.fn().mockResolvedValue({ id: "f9" }) }));
vi.mock("@/shared/api/generated/client-facts/client-facts", () => ({
  useListFactCustomers: () => ({ data: [{ id: "a1", name: "Keka HR" }] }),
  useCreateClientFact: () => ({ mutateAsync: api.create, isPending: false }),
}));

describe("NewFactDialog", () => {
  it("asks what stands in for the customer only for an anonymised fact, and sends it", async () => {
    render(<NewFactDialog onClose={vi.fn()} onMade={vi.fn()} />);
    expect(screen.queryByLabelText(/What stands in for the customer/)).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Customer"), "a1");
    await userEvent.selectOptions(screen.getByLabelText("Show the customer's name?"), "anonymised");
    await userEvent.type(screen.getByLabelText(/What stands in for the customer/), "a UK payroll and HR software provider");
    await userEvent.type(screen.getByLabelText("The fact, in words"), "A mid-size firm cut setup to 4 weeks");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.create).toHaveBeenCalledWith({ data: expect.objectContaining({ account_id: "a1", named: false, anonymised_name: "a UK payroll and HR software provider" }) });
  });
});
