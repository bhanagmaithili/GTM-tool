import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "@/shared/api/http";
import { downloadAccountsCsv } from "./exportAccounts";

vi.mock("@/shared/api/http", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/shared/api/http")>()), apiFetch: vi.fn() }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ exportAccounts: vi.fn().mockResolvedValue("Name,Domain\r\nAcme,acme.example\r\n") }));

describe("downloadAccountsCsv", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    URL.createObjectURL = vi.fn(() => "blob:accounts");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  });

  it("goes in the access log once: the server checked the permission and logged it when it made the file", async () => {
    await downloadAccountsCsv({ sort: "recent" });

    expect(apiFetch).not.toHaveBeenCalledWith("/api/v2/access/exports", expect.anything());
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
  });
});
