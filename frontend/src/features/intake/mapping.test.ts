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
