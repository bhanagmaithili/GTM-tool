import { describe, expect, it } from "vitest";

import { profileUrl, readPage } from "./linkedinPage";

function page(html: string, title = "LinkedIn"): Document {
  const doc = document.implementation.createHTMLDocument(title);
  doc.body.innerHTML = html;
  return doc;
}

describe("reading a LinkedIn page", () => {
  it("keeps a profile's address as the CRM stores it", () => {
    expect(profileUrl("https://www.linkedin.com/in/sumant-g/recent-activity/?trk=x")).toBe("https://www.linkedin.com/in/sumant-g");
    expect(profileUrl("https://www.linkedin.com/company/acme/")).toBeUndefined();
  });

  it("reads a profile's name, headline and current company from what screen readers get", () => {
    const doc = page(`<main><section><div><div><div><h1>Sumant Ghorpade</h1></div><div class="text-body-medium">Head of Implementation</div></div></div>
      <button aria-label="Current company: Loylty Rewardz. Click to skip to experience card"></button></section></main>`);
    expect(readPage(doc, "https://www.linkedin.com/in/sumant-g/")).toMatchObject({
      kind: "profile", url: "https://www.linkedin.com/in/sumant-g", name: "Sumant Ghorpade", headline: "Head of Implementation", company: "Loylty Rewardz",
    });
  });

  it("reads a company page's name and website, and a job post's title and company", () => {
    const about = page(`<main><h1> Acme  Inc </h1><dl><dt>Website</dt><dd><a href="https://acme.com">acme.com</a></dd></dl></main>`);
    expect(readPage(about, "https://www.linkedin.com/company/acme/about/")).toMatchObject({ kind: "company", company: "Acme Inc", website: "https://acme.com" });
    const job = page(`<main><h1>Implementation Consultant</h1><div class="job-details-jobs-unified-top-card__company-name"><a href="/company/acme/">Acme</a></div></main>`);
    expect(readPage(job, "https://www.linkedin.com/jobs/view/4012345678/")).toMatchObject({ kind: "job", jobTitle: "Implementation Consultant", company: "Acme" });
    expect(readPage(page("<main></main>"), "https://www.linkedin.com/feed/").kind).toBe("other");
  });
});
