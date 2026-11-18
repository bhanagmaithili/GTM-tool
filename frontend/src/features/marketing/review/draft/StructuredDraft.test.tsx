import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { DraftTabs } from "./DraftTabs";
import { humanise, parseDoc, plain } from "./structured";

const CASE = {
  named: false,
  client_label: "a mid-size lender",
  headline: "How a lender cut onboarding time",
  snapshot: { industry: "Financial services", size: "500 to 1,000 staff", region: "UK" },
  challenge: "Their team couldn\\u2019t keep up with onboarding [S:fact:abc-123] and the process was [to confirm: how long it took].",
  what_beacon_did: "Beacon’s agents took over the implementation work.",
  results: "Onboarding got faster [S:fact:def-456].",
  extra_note: "kept",
};
const BODY = JSON.stringify(CASE);

function Harness({ kind = "case_study", body = BODY, canEdit = true, highlights }: { kind?: string; body?: string; canEdit?: boolean; highlights?: string[] }) {
  const [value, setValue] = useState(body);
  return (
    <>
      <DraftTabs kind={kind} value={value} onChange={setValue} canEdit={canEdit} highlights={highlights} />
      <output data-testid="body">{value}</output>
    </>
  );
}

describe("a case study draft", () => {
  it("opens on a Preview, never raw JSON: headline, who it is about, snapshot table, the three parts", () => {
    render(<Harness />);
    expect(screen.getByRole("heading", { name: "How a lender cut onboarding time" })).toBeInTheDocument();
    expect(screen.getByLabelText("Who this is about")).toHaveTextContent("Client: a mid-size lender. The client is not named (anonymised).");
    const snapshot = screen.getByRole("region", { name: "Snapshot" });
    expect(within(snapshot).getByText("Industry")).toBeInTheDocument();
    expect(within(snapshot).getByText("Financial services")).toBeInTheDocument();
    expect(within(snapshot).getByText("500 to 1,000 staff")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Challenge" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What Beacon did" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Results" })).toBeInTheDocument();
    const shown = screen.getByLabelText("Draft preview").textContent ?? "";
    expect(shown).not.toContain('"snapshot"');
    expect(shown).not.toContain("{");
  });

  it("decodes escaped characters, hides source tags and marks the [to confirm] placeholder", () => {
    render(<Harness />);
    const challenge = screen.getByRole("region", { name: "Challenge" });
    expect(challenge).toHaveTextContent("Their team couldn’t keep up with onboarding and the process was [to confirm: how long it took].");
    expect(within(challenge).getByText("[to confirm: how long it took]").tagName).toBe("MARK");
    expect(screen.getByRole("region", { name: "What Beacon did" })).toHaveTextContent("Beacon’s agents took over the implementation work.");
    expect(screen.getByRole("region", { name: "Results" })).toHaveTextContent("Onboarding got faster.");
    expect(screen.getByLabelText("Draft preview").textContent).not.toContain("[S:fact");
  });

  it("shows a key it does not know as a titled part, after the known ones", () => {
    render(<Harness />);
    const names = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(names).toEqual(["Snapshot", "Challenge", "What Beacon did", "Results", "Extra note"]);
  });

  it("says a named client is named", () => {
    render(<Harness body={JSON.stringify({ ...CASE, named: true })} />);
    expect(screen.getByLabelText("Who this is about")).toHaveTextContent("The client is named.");
  });

  it("marks a quote the Checker flagged", () => {
    render(<Harness highlights={["agents took over"]} />);
    expect(screen.getByText("agents took over").tagName).toBe("MARK");
  });

  it("shows no Edit tab to someone who cannot edit", () => {
    render(<Harness canEdit={false} />);
    expect(screen.queryByRole("tab", { name: "Edit" })).not.toBeInTheDocument();
  });

  it("Edit writes the same JSON back and keeps every key it did not touch", () => {
    render(<Harness />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Industry"), { target: { value: "Banking" } });
    fireEvent.change(screen.getByLabelText("Headline"), { target: { value: "A new headline" } });
    const saved = JSON.parse(screen.getByTestId("body").textContent ?? "");
    expect(saved.snapshot).toEqual({ industry: "Banking", size: "500 to 1,000 staff", region: "UK" });
    expect(saved.headline).toBe("A new headline");
    expect(saved.named).toBe(false);
    expect(saved.client_label).toBe("a mid-size lender");
    expect(saved.extra_note).toBe("kept");
    expect(saved.challenge).toBe(CASE.challenge);
  });
});

describe("any other structured draft", () => {
  it("a video script as JSON reads as titled parts, with lists and a nested table", () => {
    const body = JSON.stringify({ title: "Product tour", hook: "Open on the dashboard", scenes: ["Intro", "Demo", "Close"], timing: { total: "90 seconds", pace: "steady" }, cues: [{ at: "0:10", note: "Show the list" }] });
    render(<Harness kind="video" body={body} />);
    expect(screen.getByRole("heading", { name: "Product tour" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Hook" })).toHaveTextContent("Open on the dashboard");
    expect(within(screen.getByRole("region", { name: "Scenes" })).getAllByRole("listitem")).toHaveLength(3);
    expect(within(screen.getByRole("region", { name: "Timing" })).getByText("90 seconds")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Cues" })).toHaveTextContent("Show the list");
    expect(screen.getByLabelText("Draft preview").textContent).not.toContain("{");
  });

  it("a page-shaped body on a page kind still gets the page Preview", () => {
    render(<Harness kind="page" body={JSON.stringify({ h1: "The headline", answer_first: "Up front.", sections: [{ heading: "First", body: "Text" }] })} />);
    expect(screen.getByLabelText("How it may look in search")).toBeInTheDocument();
  });

  it("a page-kind body that is JSON but not a page draft is still not raw JSON", () => {
    render(<Harness kind="page" body={JSON.stringify({ notes: "Hello there", items: ["a", "b"] })} />);
    expect(screen.getByRole("region", { name: "Notes" })).toHaveTextContent("Hello there");
  });

  it("plain text stays the plain text box", () => {
    render(<Harness kind="case_study" body="Just some words" />);
    expect(screen.getByDisplayValue("Just some words")).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Preview" })).not.toBeInTheDocument();
  });

  it("a list of words edits one per line and writes back a list; a list of objects is kept", () => {
    const body = JSON.stringify({ title: "T", scenes: ["a", "b"], cues: [{ at: "0:10" }] });
    render(<Harness kind="video" body={body} />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Scenes (one per line)"), { target: { value: "a\nb\nc" } });
    const saved = JSON.parse(screen.getByTestId("body").textContent ?? "");
    expect(saved.scenes).toEqual(["a", "b", "c"]);
    expect(saved.cues).toEqual([{ at: "0:10" }]);
  });
});

describe("structured helpers", () => {
  it("humanises keys", () => {
    expect(humanise("what_beacon_did")).toBe("What Beacon did");
    expect(humanise("client_label")).toBe("Client label");
    expect(humanise("seoTitle")).toBe("SEO title");
  });
  it("decodes twice-escaped text and strips tags", () => {
    expect(plain("It\\u2019s here [S:fact:1].")).toBe("It’s here.");
  });
  it("reads only JSON objects", () => {
    expect(parseDoc("[1,2]")).toBeNull();
    expect(parseDoc("{}")).toBeNull();
    expect(parseDoc("text")).toBeNull();
    expect(parseDoc('{"a":1}')).toEqual({ a: 1 });
  });
});
