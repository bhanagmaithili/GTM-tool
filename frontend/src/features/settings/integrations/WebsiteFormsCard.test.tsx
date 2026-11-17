import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { WebsiteSetup } from "@/shared/api/generated/model";
import { WebsiteFormsCard } from "./WebsiteFormsCard";

const api = vi.hoisted(() => ({
  data: null as unknown,
  secret: vi.fn(),
  forms: vi.fn(),
  setQueryData: vi.fn(),
}));

vi.mock("@tanstack/react-query", async (load) => ({
  ...(await load<object>()),
  useQueryClient: () => ({ setQueryData: api.setQueryData }),
}));
vi.mock("@/shared/api/generated/intake/intake", () => ({
  useGetWebsiteSetup: () => ({ data: api.data }),
  getGetWebsiteSetupQueryKey: () => ["website"],
  putWebsiteSecret: api.secret,
  putWebsiteForms: api.forms,
}));

const view = (fields: Partial<WebsiteSetup> = {}): WebsiteSetup => ({
  secret_set: false,
  secret_hint: null,
  last_delivery_at: null,
  webhook_path: "/api/v2/intake/webhooks/framer/",
  forms: [],
  captures_unmade: 0,
  ...fields,
});

describe("Settings: Website forms", () => {
  beforeEach(() => {
    for (const mock of [api.secret, api.forms, api.setQueryData])
      mock.mockReset();
    api.data = view();
  });

  it("tells the owner to make up the secret, not to copy one from Framer", () => {
    render(<WebsiteFormsCard />);
    expect(screen.getByText(/Make up a secret of at least 32 characters, put it in the Framer form's webhook settings, and paste the same one here\./)).toBeTruthy();
    expect(screen.queryByText(/Framer shows/)).toBeNull();
  });

  it("never shows the secret, only whether it is set and its last four", () => {
    api.data = view({ secret_set: true, secret_hint: "abcd" });
    render(<WebsiteFormsCard />);
    expect(screen.getByText(/Set, ends in ····abcd/)).toBeTruthy();
    expect(
      (screen.getByLabelText("Signing secret") as HTMLInputElement).value,
    ).toBe("");
  });

  it("saves a pasted secret and clears the field", async () => {
    api.secret.mockResolvedValue(
      view({ secret_set: true, secret_hint: "5678" }),
    );
    render(<WebsiteFormsCard />);
    fireEvent.change(screen.getByLabelText("Signing secret"), {
      target: { value: "framer-secret-12345678" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save secret" }));
    await waitFor(() =>
      expect(api.secret).toHaveBeenCalledWith({
        secret: "framer-secret-12345678",
      }),
    );
    await waitFor(() =>
      expect(
        (screen.getByLabelText("Signing secret") as HTMLInputElement).value,
      ).toBe(""),
    );
  });

  it("adds a form row and saves the table", async () => {
    api.forms.mockResolvedValue(view());
    render(<WebsiteFormsCard />);
    fireEvent.click(screen.getByRole("button", { name: /Add form/ }));
    fireEvent.change(screen.getByLabelText("Form key"), {
      target: { value: "demo-request" },
    });
    fireEvent.change(screen.getByLabelText("Form label"), {
      target: { value: "Website demo request" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() =>
      expect(api.forms).toHaveBeenCalledWith({
        forms: [
          {
            form_key: "demo-request",
            label: "Website demo request",
            lead_type: "demo_request",
            channel: null,
            side: "sales",
            active: true,
          },
        ],
      }),
    );
  });

  it("warns when deliveries were kept without a lead", () => {
    api.data = view({ captures_unmade: 2 });
    render(<WebsiteFormsCard />);
    expect(screen.getByRole("alert").textContent).toMatch(
      /2 submissions were kept/,
    );
  });
});
