/** Mapping an event or webinar list's columns, whatever its layout, to lead fields. */
interface LeadFieldDef {
  key: string;
  label: string;
  hints: readonly string[];
  /** Hints too generic to match inside a longer header ("Message content"); they only match a whole header. */
  exactOnly?: readonly string[];
}

export const LEAD_FIELDS: readonly LeadFieldDef[] = [
  { key: "email", label: "Email", hints: ["email", "e mail", "email address", "work email", "business email", "mail"] },
  { key: "first_name", label: "First name", hints: ["first name", "firstname", "first", "given name", "fname"] },
  { key: "last_name", label: "Last name", hints: ["last name", "lastname", "surname", "family name", "last", "lname"] },
  { key: "name", label: "Full name", hints: ["name", "full name", "fullname", "attendee", "attendee name", "contact name", "registrant"] },
  { key: "company", label: "Company", hints: ["company", "company name", "organization", "organisation", "account", "employer"] },
  { key: "linkedin_url", label: "LinkedIn URL", hints: ["linkedin", "linkedin url", "linkedin profile", "profile url"] },
  { key: "website", label: "Website", hints: ["website", "domain", "company website", "company domain", "url"] },
  { key: "title", label: "Title", hints: ["title", "job title", "designation", "position", "job role", "role"] },
  { key: "phone", label: "Phone", hints: ["phone", "phone number", "mobile", "mobile number", "telephone", "contact number"] },
  { key: "country", label: "Country", hints: ["country", "location"] },
  { key: "message", label: "Notes", hints: ["notes", "comments", "message", "question", "questions", "remarks"] },
  { key: "campaign", label: "Campaign", hints: ["campaign", "campaign name"] },
  { key: "utm_campaign", label: "UTM campaign", hints: ["utm campaign", "utm campaign name"] },
  { key: "asset", label: "Asset", hints: ["asset", "asset name", "ad name", "creative"] },
  { key: "utm_source", label: "UTM source", hints: ["utm source", "traffic source", "lead source"], exactOnly: ["source"] },
  { key: "utm_medium", label: "UTM medium", hints: ["utm medium"], exactOnly: ["medium"] },
  { key: "utm_content", label: "UTM content", hints: ["utm content"], exactOnly: ["content"] },
  { key: "utm_term", label: "UTM term", hints: ["utm term", "search term"], exactOnly: ["term", "keyword"] },
  { key: "landing_page_url", label: "Landing page URL", hints: ["landing page", "landing page url", "page url", "first page"] },
];

export type LeadField = string;

/** The attribution fields, in the order they are shown. */
export const ATTRIBUTION_FIELDS = ["campaign", "asset", "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "landing_page_url"] as const;
export type AttributionKey = (typeof ATTRIBUTION_FIELDS)[number];
export const isAttributionField = (key: string | null): key is AttributionKey => ATTRIBUTION_FIELDS.includes(key as AttributionKey);

const tidy = (header: string) =>
  header
    .toLowerCase()
    .replace(/[_\-.:/()]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();

/** For each column, the field its header most likely holds; exact names win over partial ones, and each field is used once. */
export function suggestMapping(headers: string[]): (LeadField | null)[] {
  const used = new Set<LeadField>();
  // Attribution fields are checked first so "Campaign name" or "Landing page URL" don't fall to Full name or Website.
  const order = [...LEAD_FIELDS.filter((field) => isAttributionField(field.key)), ...LEAD_FIELDS.filter((field) => !isAttributionField(field.key))];
  const pick = (header: string, exact: boolean) => {
    const name = tidy(header);
    const found = order.find(
      (field) =>
        !used.has(field.key) &&
        (field.hints.some((hint) => (exact ? name === hint : ` ${name} `.includes(` ${hint} `))) || (exact && (field.exactOnly ?? []).includes(name))),
    );
    if (found) used.add(found.key);
    return found?.key ?? null;
  };
  const exact = headers.map((header) => pick(header, true));
  return exact.map((field, index) => field ?? pick(headers[index], false));
}

/** The list's rows as leads: mapped columns become fields, the rest is kept under their own headers. */
export function toLeads(rows: string[][], headers: string[], mapping: (LeadField | null)[]): Record<string, string>[] {
  return rows
    .map((row) => {
      const lead: Record<string, string> = {};
      headers.forEach((header, index) => {
        const value = (row[index] ?? "").trim();
        if (!value) return;
        const field = mapping[index];
        lead[field ?? header] = field && lead[field] ? `${lead[field]} ${value}` : value;
      });
      return lead;
    })
    .filter((lead) => Object.keys(lead).length > 0);
}
