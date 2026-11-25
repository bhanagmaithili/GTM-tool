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

  it("says plainly which agent step would not run by itself, and shows no note when there is none", () => {
    h.view = {
      step_preflight: [{ stage: "draft", label: "Draft", agent: "longform", kind: "real" }],
      step_notes: ["Step 7 (Social Sharing): the agent 'social-drafter' drafts too, but an earlier step drafts first, so this one is not run by itself. Set its Agent action to say what it does."],
    };
    const first = show();
    expect(screen.getByTestId("steps-note")).toHaveTextContent("Step 7 (Social Sharing)");
    expect(screen.getByTestId("steps-preflight")).toHaveTextContent("Draftlongform");
    first.unmount();
    h.view = { step_preflight: [{ stage: "draft", label: "Draft", agent: "longform", kind: "real" }], step_notes: [] };
    show();
    expect(screen.queryByTestId("steps-note")).toBeNull();
  });
});
