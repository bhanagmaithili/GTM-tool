import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PartnerPerson } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PartnerAccountsActions } from "./PartnerAccountsActions";

const api = vi.hoisted(() => ({ add: vi.fn(), upload: vi.fn() }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  getListPartnerAccountsQueryKey: () => ["partner-accounts"],
  useAddPartnerAccount: (options: { mutation?: { onSuccess?: (account: unknown) => void } }) => ({
    isPending: false,
    mutate: (variables: unknown) => {
      api.add(variables);
      options.mutation?.onSuccess?.({ id: "c1", name: "Infosys" });
    },
  }),
  useImportPartnerAccounts: (options: { mutation?: { onSuccess?: (done: unknown) => void } }) => ({
    isPending: false,
    mutate: (variables: unknown) => {
      api.upload(variables);
      options.mutation?.onSuccess?.({ created: 2, already: 1, refused: [{ row: 4, name: "Capgemini", reason: "nobody@beacon.li isn't a user here." }] });
    },
  }),
}));
vi.mock("./usePartnerTags", () => ({ usePartnerTags: () => ({ partner_type: [{ value: "GSI", label: "GSI" }], platforms: [], tier: [{ value: "A", label: "A" }], motion: [], source: [] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1" } }) }));

const team: PartnerPerson[] = [
  { id: "u1", name: "Shahruk", role: "ae" },
  { id: "u2", name: "Anandraj", role: "ae" },
];

function open() {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <PartnerAccountsActions team={team} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("Adding and importing partner accounts", () => {
  beforeEach(() => vi.clearAllMocks());

  it("adds an account with the owner and tags picked, the owner starting as me", async () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: /Add account/ }));
    const add = screen.getByRole("button", { name: "Add partner account" });
    expect(add).toBeDisabled();

    fireEvent.change(screen.getByPlaceholderText("Infosys"), { target: { value: "Infosys" } });
    fireEvent.change(screen.getByPlaceholderText("infosys.com"), { target: { value: "https://infosys.com" } });
    expect(add).toBeEnabled();
    fireEvent.change(screen.getByLabelText("Tier"), { target: { value: "A" } });
    fireEvent.click(add);

    await waitFor(() => expect(api.add).toHaveBeenCalled());
    expect(api.add).toHaveBeenCalledWith({
      data: { name: "Infosys", domain: "https://infosys.com", ae_id: "u1", sdr_id: null, partner_types: [], platforms: [], tier: "A", motion: null, source: null },
    });
  });

  it("imports a file and lists each refused row with why", async () => {
    open();
    await userEvent.click(screen.getByRole("button", { name: /Import/ }));
    await userEvent.click(await screen.findByRole("menuitem", { name: /Import a file/ }));
    const file = new File(["Account,Domain,Partner AE\n"], "partners.csv", { type: "text/csv" });
    fireEvent.change(screen.getByLabelText("Choose a CSV or XLSX file"), { target: { files: [file] } });
    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));

    await waitFor(() => expect(api.upload).toHaveBeenCalled());
    const done = await screen.findByTestId("partner-import-result");
    expect(done).toHaveTextContent("2 added, 1 already partner accounts, 1 refused");
    expect(done).toHaveTextContent("Row 4, Capgemini: nobody@beacon.li isn't a user here.");
  });
});
