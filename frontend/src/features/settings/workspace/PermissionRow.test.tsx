import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { PermissionInfo } from "@/shared/api/generated/model";
import { PermissionRow } from "./PermissionRow";

const permission = (key: string, label: string): PermissionInfo => ({ key, label, does: "Does a thing.", group: "Marketing", roles: [] }) as PermissionInfo;
const draw = (p: PermissionInfo) => render(<table><tbody><PermissionRow permission={p} roles={["ae", "sdr", "marketing"] as const} selected={() => false} editable onToggle={vi.fn()} /></tbody></table>);

describe("the role matrix row", () => {
  it("shows a switch for the Admin column and each role on an ordinary permission", () => {
    draw(permission("export_lists", "Export lists"));
    expect(screen.getAllByRole("switch")).toHaveLength(4);
    expect(screen.queryByText(/personal grant by name/)).toBeNull();
  });

  it("shows no switches for Run the marketing plan, and says who may have it", () => {
    draw(permission("marketing_admin", "Run the marketing plan"));
    expect(screen.queryAllByRole("switch")).toHaveLength(0);
    expect(screen.getByText("CEO by role; everyone else, admins included, only by a personal grant by name")).toBeTruthy();
  });
});
