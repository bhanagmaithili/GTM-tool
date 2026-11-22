import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DerivedChecker } from "./DerivedChecker";

describe("DerivedChecker", () => {
  it("shows the agent of the Review step whose action is checker, read only", () => {
    render(<DerivedChecker steps={[{ agent_action: "draft", studio_agent: "social-drafter" }, { agent_action: "checker", studio_agent: "checker-short-formats" }]} />);
    expect(screen.getByText("Checker")).toBeTruthy();
    expect(screen.getByText("checker-short-formats")).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("shows nothing without a checker step, with one switched off or with no agent named", () => {
    const { container, rerender } = render(<DerivedChecker steps={[{ agent_action: "draft", studio_agent: "social-drafter" }]} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<DerivedChecker steps={[{ agent_action: "checker", studio_agent: "checker-short-formats", enabled: false }]} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<DerivedChecker steps={[{ agent_action: "checker", studio_agent: "none" }]} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<DerivedChecker />);
    expect(container).toBeEmptyDOMElement();
  });
});
