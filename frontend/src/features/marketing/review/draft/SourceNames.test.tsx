import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { DraftTabs } from "./DraftTabs";
import { sourceWords } from "./structured";

const A = "9d2eaef3-6f1a-4c53-9d0b-1a2b3c4d5e6f";
const B = "0b7c1d2e-3f4a-4b5c-8d6e-7f8091a2b3c4";
const GONE = "11111111-2222-4333-8444-555555555555";
const NAMES = { [A]: "Cut onboarding from 14 to 6 weeks (6 weeks)", [B]: "Saved 120 hours (120 hours)" };

const caseStudy = (results: unknown, extra: Record<string, unknown> = {}) =>
  JSON.stringify({ named: false, client_label: "a UK lender", headline: "Faster onboarding", snapshot: { industry: "Finance" }, challenge: "Slow.", what_beacon_did: "Automated it.", results, ...extra });

function Harness({ body, names = NAMES, canEdit = true }: { body: string; names?: Record<string, string>; canEdit?: boolean }) {
  const [value, setValue] = useState(body);
  return (
    <>
      <DraftTabs kind="case_study" value={value} onChange={setValue} canEdit={canEdit} factNames={names} />
      <output data-testid="body">{value}</output>
    </>
  );
}

const preview = () => screen.getByLabelText("Draft preview");
const noIds = () => expect(preview().textContent ?? "").not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}-|S:fact/i);

describe("a case study's Source cells", () => {
  it("shows what the fact says, not its id", () => {
    render(<Harness body={caseStudy([{ metric: "Onboarding", value: "6 weeks", source: `S:fact:${A}` }])} />);
    expect(preview()).toHaveTextContent("Cut onboarding from 14 to 6 weeks (6 weeks)");
    noIds();
  });

  it("says 'Approved fact' for an id the lookup does not know, and never an id", () => {
    render(<Harness body={caseStudy([{ metric: "Onboarding", value: "6 weeks", source: `S:fact:${GONE}` }])} />);
    expect(preview()).toHaveTextContent("Approved fact");
    noIds();
  });

  it("names each fact when a cell holds several (comma or semicolon) and when it holds a bare id", () => {
    render(<Harness body={caseStudy([{ source: `S:fact:${A}, S:fact:${B}` }, { source: `${B}; [S:fact:${A}]` }])} />);
    expect(preview()).toHaveTextContent("Cut onboarding from 14 to 6 weeks (6 weeks), Saved 120 hours (120 hours)");
    expect(preview()).toHaveTextContent("Saved 120 hours (120 hours), Cut onboarding from 14 to 6 weeks (6 weeks)");
    noIds();
  });

  it("works for a list of sources and for a cell with words around the tag", () => {
    render(<Harness body={caseStudy({ headline_metric: "6 weeks", sources: [`S:fact:${A}`, `S:fact:${GONE}`] }, { notes_from: `Their finance lead, via S:fact:${B}` })} />);
    expect(preview()).toHaveTextContent("Cut onboarding from 14 to 6 weeks (6 weeks)");
    expect(preview()).toHaveTextContent("Approved fact");
    noIds();
  });

  it("calls a client permission and any other kind of source by a plain word", () => {
    render(<Harness body={caseStudy([{ source: `S:permission:${GONE}` }, { source: `S:library:${GONE}` }])} />);
    expect(preview()).toHaveTextContent("Client permission");
    expect(preview()).toHaveTextContent("Source");
    noIds();
  });

  it("hides a source tag left bare in running words, and shows no id when no names came with the piece", () => {
    render(<Harness body={caseStudy([{ metric: "Onboarding", source: `S:fact:${A}` }], { challenge: `Slow onboarding S:fact:${A} hurt them.` })} names={{}} />);
    expect(preview()).toHaveTextContent("Slow onboarding hurt them.");
    expect(preview()).toHaveTextContent("Approved fact");
    noIds();
  });

  it("hides a bracketed tag with a real id in running words without leaving empty brackets", () => {
    render(<Harness body={caseStudy([{ source: `S:fact:${A}` }], { challenge: `Slow onboarding [S:fact:${A}] hurt them [S:fact:${B}].` })} />);
    expect(preview()).toHaveTextContent("Slow onboarding hurt them.");
    expect(preview().textContent ?? "").not.toContain("[]");
    noIds();
  });

  it("leaves the stored draft and the Edit tab exactly as written", () => {
    const body = caseStudy([{ source: `S:fact:${A}` }], { source: `S:fact:${A}` });  // a Source field of its own, so the Edit tab has a plain field for it
    render(<Harness body={body} />);
    expect(screen.getByTestId("body").textContent).toBe(body);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }), { button: 0 });
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    expect(screen.getAllByRole("textbox").map((box) => (box as HTMLInputElement).value).join(" ")).toContain(`S:fact:${A}`);  // the editor shows the real text; only the Preview reads it as words
    expect(screen.getByTestId("body").textContent).toBe(body);
  });
});

describe("sourceWords", () => {
  it("turns tags into names, once each, and leaves plain words alone", () => {
    expect(sourceWords(`S:fact:${A} S:fact:${A}`, NAMES)).toBe("Cut onboarding from 14 to 6 weeks (6 weeks)");
    expect(sourceWords("Their finance lead", NAMES)).toBe("Their finance lead");
    expect(sourceWords(`From [S:fact:${B}] and a call`, NAMES)).toBe("From Saved 120 hours (120 hours) and a call");
    expect(sourceWords(`S:fact:${A.toUpperCase()}`, NAMES)).toBe("Cut onboarding from 14 to 6 weeks (6 weeks)");
  });
});
