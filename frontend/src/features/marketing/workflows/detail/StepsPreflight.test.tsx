import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { StepsPreflight } from "./StepsPreflight";

const h = vi.hoisted(() => ({ view: undefined as unknown }));
vi.mock("../sections/useChannelTemplate", () => ({ useChannelTemplate: () => ({ view: h.view }) }));

const show = () => render(<QueryClientProvider client={new QueryClient()}><StepsPreflight channelId="c1" /></QueryClientProvider>);

describe("StepsPreflight", () => {
  it("shows each stage with the agent the saved steps bind to, flagging a stage with none", () => {
    h.view = { step_preflight: [{ stage: "draft", label: "Draft", agent: "community-answer", kind: "real" }, { stage: "recheck", label: "Check", agent: null, kind: "none" }, { stage: "package", label: "Package", agent: null, kind: "by_hand" }] };
    show();
    const box = screen.getByTestId("steps-preflight");
    expect(box).toHaveTextContent("Draftcommunity-answer");
    expect(box).toHaveTextContent("CheckNo agent named: this stage would be refused");
    expect(box).toHaveTextContent("PackageDone by hand");
  });

  it("shows nothing before a template is read or when no stage has an agent step", () => {
    h.view = undefined;
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
  });
});
