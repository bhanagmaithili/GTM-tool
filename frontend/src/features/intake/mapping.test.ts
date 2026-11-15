import { describe, expect, it } from "vitest";

import { suggestMapping, toLeads } from "./mapping";

describe("suggestMapping", () => {
  it("maps common event-tool headers, exact names first", () => {
    expect(suggestMapping(["First Name", "Last Name", "Email Address", "Company Name", "Job Title", "Phone (mobile)", "Ticket type"])).toEqual([
      "first_name",
      "last_name",
      "email",
      "company",
      "title",
      "phone",
      null,
    ]);
  });

  it("uses each field once, and reads snake_case and dashes", () => {
    expect(suggestMapping(["attendee_name", "work-email", "Email", "organisation", "company_website"])).toEqual(["name", "email", null, "company", "website"]);
  });
});

describe("suggestMapping LinkedIn", () => {
  it("reads LinkedIn columns as the profile, not the website", () => {
    expect(suggestMapping(["Email", "LinkedIn Profile", "Company website"])).toEqual(["email", "linkedin_url", "website"]);
    expect(suggestMapping(["Email", "LinkedIn URL"])).toEqual(["email", "linkedin_url"]);
  });
});

describe("suggestMapping attribution", () => {
  it("maps UTM and campaign columns without stealing name, source-less or website columns", () => {
    expect(
      suggestMapping(["Email", "Full Name", "utm_source", "utm_medium", "Campaign Name", "utm_campaign", "utm_content", "utm_term", "Asset", "Landing Page URL", "Company website"]),
    ).toEqual(["email", "name", "utm_source", "utm_medium", "campaign", "utm_campaign", "utm_content", "utm_term", "asset", "landing_page_url", "website"]);
  });

  it("takes bare Source, Medium, Content, Keyword headers whole, but not inside longer ones", () => {
    expect(suggestMapping(["Source", "Medium", "Content", "Keyword"])).toEqual(["utm_source", "utm_medium", "utm_content", "utm_term"]);
    expect(suggestMapping(["Page content", "Data source"])).toEqual([null, null]);
  });

  it("keeps a bare URL column as the website", () => {
    expect(suggestMapping(["Email", "URL"])).toEqual(["email", "website"]);
  });
});

describe("toLeads", () => {
  it("keeps unmapped columns under their headers and skips empty rows", () => {
    const headers = ["Name", "Email", "Ticket type"];
    const rows = [
      ["Cara Fox", "cara@harbor.example", "VIP"],
      ["", "", ""],
    ];
    expect(toLeads(rows, headers, ["name", "email", null])).toEqual([{ name: "Cara Fox", email: "cara@harbor.example", "Ticket type": "VIP" }]);
  });
});
