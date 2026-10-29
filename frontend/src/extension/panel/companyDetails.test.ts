import { describe, expect, it } from "vitest";

import type { AccountListItem } from "@/shared/api/generated/model";
import { detailsFromPage, domainFromEmail, domainOf, employeeCount, missingDetails } from "./companyDetails";

describe("a company's details from LinkedIn", () => {
  it("reads sizes as the CRM's imports do, and websites and work emails as domains", () => {
    expect([employeeCount("10,001+ employees"), employeeCount("51-200 employees"), employeeCount("2-10 employees"), employeeCount("1.5k"), employeeCount(undefined)]).toEqual([10001, 51, 2, 1500, undefined]);
    expect([domainOf("https://www.acme.com/about"), domainOf("news.microsoft.com"), domainOf("")]).toEqual(["acme.com", "news.microsoft.com", undefined]);
    expect([domainFromEmail("jane@acme.io"), domainFromEmail("jane@gmail.com"), domainFromEmail("not an email")]).toEqual(["acme.io", undefined, undefined]);
  });

  it("offers only what the account is missing, never replacing what's set", () => {
    const details = detailsFromPage({ kind: "company", url: "", title: "", company: "Acme", website: "https://acme.com", industry: "Software Development", size: "51-200 employees", headquarters: "Austin, Texas" });
    const account = { id: "a1", name: "Acme", domain_unresolved: true, industry: "Banking", employee_count: null, headquarters: null } as unknown as AccountListItem;
    expect(missingDetails(account, details)).toEqual([
      { label: "Website", value: "acme.com" },
      { label: "Employees", value: "51" },
      { label: "Headquarters", value: "Austin, Texas" },
    ]);
    expect(missingDetails({ ...account, domain_unresolved: false, employee_count: 80, headquarters: "Austin" }, details)).toEqual([]);
  });
});
