import { render, screen } from "@testing-library/react";
import { Suspense } from "react";
import { describe, expect, it, vi } from "vitest";

import { RoleShell } from "./RoleShell";

const auth = vi.hoisted(() => ({ role: "ae" as string | undefined }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ user: auth.role ? { role: auth.role } : null }) }));
vi.mock("./AppShell", () => ({ default: () => <p>Full app</p> }));
vi.mock("./FinanceShell", () => ({ default: () => <p>Finance frame</p> }));

const open = () => render(<Suspense fallback={null}><RoleShell /></Suspense>);

describe("the frame chosen by role", () => {
  it("gives a Finance account the Finance frame", async () => {
    auth.role = "finance";
    open();
    expect(await screen.findByText("Finance frame")).toBeInTheDocument();
    expect(screen.queryByText("Full app")).toBeNull();
  });

  it.each(["ae", "sdr", "marketing", "marketing_head", "admin", "sales_head", "ceo", "superadmin"])("gives %s the full app, as before", async (role) => {
    auth.role = role;
    open();
    expect(await screen.findByText("Full app")).toBeInTheDocument();
  });

  it("keeps the full app while the session loads", async () => {
    auth.role = undefined;
    open();
    expect(await screen.findByText("Full app")).toBeInTheDocument();
  });
});
