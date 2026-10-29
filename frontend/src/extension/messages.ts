/** What the extension's parts say to each other. */
import type { PersonLookup, CompanyLookup } from "@/shared/api/generated/model";

/** What the LinkedIn page shows, read from the page the rep is on when the panel or the badge asks. */
export interface PageContext {
  kind: "profile" | "company" | "job" | "other";
  url: string;
  title: string;
  name?: string;
  headline?: string;
  company?: string;
  website?: string;
  jobTitle?: string;
  /** A company's LinkedIn page: on a profile, their current company's; on a company page, its own. */
  companyUrl?: string;
  /** From a company page's About tab. */
  industry?: string;
  size?: string;
  headquarters?: string;
  about?: string;
}

export type Message =
  | { type: "crm-session"; token: string }
  | { type: "crm-signed-out" }
  | { type: "crm-theme"; theme: "light" | "dark" }
  | { type: "open-panel" }
  | { type: "lookup-person"; linkedin: string; name?: string; company?: string }
  | { type: "lookup-company"; name?: string; domain?: string }
  | { type: "page-context" };

export type LookupReply<T> = { ok: true; data: T; me: string } | { ok: false; signedOut: boolean };
export type PersonReply = LookupReply<PersonLookup>;
export type CompanyReply = LookupReply<CompanyLookup>;
