import { describe, expect, it } from "vitest";

import { companyFromHeadline, companyPageUrl, profileUrl, readPage, titleParts } from "./linkedinPage";

function page(html: string, title = "LinkedIn"): Document {
  const doc = document.implementation.createHTMLDocument(title);
  doc.body.innerHTML = html;
  return doc;
}

describe("reading a LinkedIn page", () => {
  it("keeps a profile's address as the CRM stores it, and reads the page title", () => {
    expect(profileUrl("https://www.linkedin.com/in/sumant-g/recent-activity/?trk=x")).toBe("https://www.linkedin.com/in/sumant-g");
    expect(profileUrl("https://www.linkedin.com/company/acme/")).toBeUndefined();
    expect(titleParts("(3) Sarthak Aitha | LinkedIn")).toEqual(["Sarthak Aitha"]);
    expect(titleParts("Associate Consultant | Inspiration Fleet | LinkedIn")).toEqual(["Associate Consultant", "Inspiration Fleet"]);
    expect(companyFromHeadline("Growth Engineer @ Beacon | Helping SaaS teams")).toBe("Beacon");
    expect(companyFromHeadline("VP Sales at Acme Corp, ex-Globex")).toBe("Acme Corp");
  });

  it("reads today's profile: the name in an h2 with scrambled classes, no company label, 'Company · School' under the headline", () => {
    const doc = page(
      `<main><section><div><div><a href="#"><h2 class="b0ak8d b0ak37">Sarthak Aitha</h2></a><p class="b0ak3r">He/Him</p></div>
        <p>Growth Engineer @ Beacon | Helping enterprise SaaS teams accelerate customer implementations</p>
        <p>Beacon.li · Pittsburg State University</p><p>San Francisco Bay Area</p><span>·</span><a>Contact info</a></div>
        <div><p><span>Beacon.li</span></p><p><span>Pittsburg State University</span></p></div></section></main>`,
      "Sarthak Aitha | LinkedIn",
    );
    expect(readPage(doc, "https://www.linkedin.com/in/sarthak-aitha-943534252/")).toMatchObject({
      kind: "profile",
      name: "Sarthak Aitha",
      headline: "Growth Engineer @ Beacon | Helping enterprise SaaS teams accelerate customer implementations",
      company: "Beacon.li",
    });
  });

  it("falls back to the headline's company, and still reads the older markup", () => {
    const noSchool = page(`<main><section><h2>Ana Diaz</h2><p>VP Implementation at Acme</p><p>Austin, Texas</p></section></main>`, "(2) Ana Diaz | LinkedIn");
    expect(readPage(noSchool, "https://www.linkedin.com/in/ana/")).toMatchObject({ name: "Ana Diaz", headline: "VP Implementation at Acme", company: "Acme" });
    const older = page(`<main><section><div><div><div><h1>Sumant Ghorpade</h1></div><div class="text-body-medium">Head of Implementation</div></div></div>
      <button aria-label="Current company: Loylty Rewardz. Click to skip to experience card"></button></section></main>`);
    expect(readPage(older, "https://www.linkedin.com/in/sumant-g/")).toMatchObject({ name: "Sumant Ghorpade", headline: "Head of Implementation", company: "Loylty Rewardz" });
    expect(readPage(page("<main></main>"), "https://www.linkedin.com/in/loading/").name).toBeUndefined();
  });

  it("reads a company page's name and website, and a job post's title and company from today's markup", () => {
    const about = page(`<main><h1> Microsoft </h1><dl><dt>Website</dt><dd><a href="https://news.microsoft.com/">news.microsoft.com</a></dd></dl></main>`, "Microsoft: About | LinkedIn");
    expect(readPage(about, "https://www.linkedin.com/company/microsoft/about/")).toMatchObject({ kind: "company", company: "Microsoft", website: "https://news.microsoft.com/" });
    const noHeading = page("<main></main>", "Microsoft: About | LinkedIn");
    expect(readPage(noHeading, "https://www.linkedin.com/company/microsoft/about/").company).toBe("Microsoft");
    const job = page(`<main><h2>About the job</h2><div aria-label="Company, Inspiration Fleet."></div></main>`, "Associate Consultant, AI Professional Services | Inspiration Fleet | LinkedIn");
    expect(readPage(job, "https://www.linkedin.com/jobs/view/4479389723/")).toMatchObject({ kind: "job", jobTitle: "Associate Consultant, AI Professional Services", company: "Inspiration Fleet" });
    expect(readPage(page("<main></main>"), "https://www.linkedin.com/feed/").kind).toBe("other");
  });

  it("reads a company's About tab, and the current company's LinkedIn page from a profile", () => {
    const about = page(
      `<main><section><h2>Overview</h2><p>Every company has a mission. What's ours? To empower every person and every organization on the planet to achieve more.</p>
        <dl><dt>Website</dt><dd><a href="https://news.microsoft.com/">news.microsoft.com</a></dd><dt>Industry</dt><dd>Software Development</dd>
        <dt>Company size</dt><dd><span>10,001+ employees</span><span>238,711 associated members</span></dd><dt>Headquarters</dt><dd>Redmond, Washington</dd></dl></section></main>`,
      "Microsoft: About | LinkedIn",
    );
    expect(readPage(about, "https://www.linkedin.com/company/microsoft/about/")).toMatchObject({
      kind: "company", companyUrl: "https://www.linkedin.com/company/microsoft/", industry: "Software Development", size: "10,001+ employees", headquarters: "Redmond, Washington",
    });  // prettier-ignore
    expect(readPage(about, "https://www.linkedin.com/company/microsoft/about/").about).toMatch(/^Every company has a mission/);
    const profile = page(`<main><section><h2>Ana Diaz</h2><p>VP at Acme</p><p>Acme · State University</p></section>
      <section><a href="https://www.linkedin.com/company/12345/" aria-label="View company: Acme">Acme</a></section></main>`, "Ana Diaz | LinkedIn");
    expect(readPage(profile, "https://www.linkedin.com/in/ana/")).toMatchObject({ company: "Acme", companyUrl: "https://www.linkedin.com/company/12345/" });
    expect(companyPageUrl("/company/acme-inc/life/")).toBe("https://www.linkedin.com/company/acme-inc/");
  });
});
