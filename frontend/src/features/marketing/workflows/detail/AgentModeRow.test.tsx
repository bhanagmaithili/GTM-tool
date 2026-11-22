import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AgentModeRow } from "./AgentModeRow";

const h = vi.hoisted(() => ({ role: "ceo" }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: h.role, is_admin: false, capabilities: [] } }) }));
const steps = [{ kind: "agent", label: "Research", studio_agent: "research" }, { kind: "agent", label: "Draft", studio_agent: "longform" }, { kind: "review", label: "Author review", studio_agent: "checker" }, { kind: "publish", label: "Publish", studio_agent: "framer-packager" }];
const view = (over = {}) => ({ editable: true, allow_agent: true, template: { agent_mode: "live", steps }, ...over }) as never;
const dl = (ui: React.ReactElement) => render(<dl>{ui}</dl>);

describe("Summary: Agent mode row", () => {
  it("says Live with a clear tag and the agents the steps name, or Test (stub), to a marketing admin", () => {
    const first = dl(<AgentModeRow view={view()} />);
    expect(screen.getByText("Live")).toBeTruthy();
    expect(screen.getByTestId("agent-mode-agents").textContent).toBe("draft=longform, check=checker, package=framer-packager");
    first.unmount();
    dl(<AgentModeRow view={view({ template: { agent_mode: "test", steps } })} />);
    expect(screen.getByText("Test (stub)")).toBeTruthy();
    expect(screen.getByTestId("agent-mode-agents").textContent).toContain("test agent");
  });
  it("is not shown to anyone else, for a type with no agent steps, or before the template loads", () => {
    h.role = "marketing";
    const a = dl(<AgentModeRow view={view()} />);
    expect(screen.queryByText("Agent mode")).toBeNull();
    a.unmount();
    h.role = "ceo";
    const b = dl(<AgentModeRow view={view({ allow_agent: false })} />);
    expect(screen.queryByText("Agent mode")).toBeNull();
    b.unmount();
    dl(<AgentModeRow view={undefined} />);
    expect(screen.queryByText("Agent mode")).toBeNull();
  });
});
