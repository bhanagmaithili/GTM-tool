import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { PlanChain } from "@/shared/api/generated/model";
import { ChainText } from "./ChainText";

const step = (over: Record<string, unknown>) => ({ label: "Step", who: null, role_label: null, nobody: false, optional: false, stage: 1, ...over });
const chain = (kind: string, steps: unknown[]) => ({ kind, kind_label: kind[0].toUpperCase() + kind.slice(1), steps }) as unknown as PlanChain;

describe("the chain in the Approver column", () => {
  it("shows every step in order, a role with its holder, an optional step and nobody yet", () => {
    render(<ChainText chains={[chain("post", [step({ label: "Review", who: "Harika" }), step({ label: "Product", who: "Priya", role_label: "the product reviewer" }),
      step({ label: "Client", nobody: true, role_label: "the person who gets the client's sign-off" }), step({ label: "Final", who: "Raghav", optional: true })])]} />);
    const text = document.body.textContent ?? "";
    expect(text).toBe("Harika, then Priya (the product reviewer), then the person who gets the client's sign-off: nobody yet, then Raghav (optional)");
    expect(screen.getByText(/nobody yet/).className).toContain("amber");
  });

  it("names each kind when there are several, and prefixes later stages only when stages differ", () => {
    render(<ChainText chains={[chain("post", [step({ who: "Harika" })]), chain("video", [step({ who: "Vinay" }), step({ who: "Raghav", stage: 2 })])]} />);
    expect(screen.getByText("Post:")).toBeTruthy();
    expect(screen.getByText("Video:")).toBeTruthy();
    expect(document.body.textContent).toContain("Vinay, then stage 2: Raghav");
    expect(document.body.textContent).not.toContain("stage 1");
  });

  it("shows the author step as the byline person", () => {
    render(<ChainText chains={[chain("founder_post", [step({ who: "Harika" }), step({ label: "Author", role_label: "the piece's author: the byline person" })])]} />);
    expect(document.body.textContent).toBe("Harika, then the piece's author: the byline person");
  });
});
