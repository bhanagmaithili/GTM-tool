import { describe, expect, it } from "vitest";

import { parsePlaybook, playbookMatches } from "./playbookLinks";

const SOP = `
<h1>Sales Lifecycle SOP</h1>
<section id="sec-outreach">
  <h2>Outreach</h2>
  <a class="tag" href="https://drive.google.com/file/d/11Zn3k6G/view" target="_blank">📞 Cold Call Playbook (BDR script)</a>
  <a class="mini-diamond no" href="#sec-account-selection">✕ No ↩</a>
  <a class="tag" href="https://drive.google.com/file/d/11Zn3k6G/view">📞 Cold Call Playbook (BDR script)</a>
</section>
<section id="sec-poc-setup">
  <h2>POC Setup / Kickoff</h2>
  <a href="https://docs.google.com/document/d/1Kickoff/edit">📄  POC   kickoff template</a>
</section>
<h1>Appendix — Supporting Library</h1>
<h2>Knowledge Bank</h2>
<a href="https://metabase-new.beacon.li/dashboard/3">Pipeline dashboard</a>
`;

describe("parsePlaybook", () => {
  it("indexes each web link once per stage, tidied, with the stage's anchor", () => {
    expect(parsePlaybook(SOP)).toEqual([
      { title: "Cold Call Playbook (BDR script)", url: "https://drive.google.com/file/d/11Zn3k6G/view", section: "Outreach", anchor: "sec-outreach" },
      { title: "POC kickoff template", url: "https://docs.google.com/document/d/1Kickoff/edit", section: "POC Setup / Kickoff", anchor: "sec-poc-setup" },
      { title: "Pipeline dashboard", url: "https://metabase-new.beacon.li/dashboard/3", section: "Supporting Library · Knowledge Bank", anchor: null },
    ]);
  });

  it("finds links by their title or their stage", () => {
    const links = parsePlaybook(SOP);
    expect(playbookMatches(links, "kickoff").map((l) => l.title)).toEqual(["POC kickoff template"]);
    expect(playbookMatches(links, "outreach script").map((l) => l.title)).toEqual(["Cold Call Playbook (BDR script)"]);
    expect(playbookMatches(links, "")).toEqual([]);
  });
});
