// Made-up records for the UI kit gallery. Nothing here reaches the API.

import type { TagColor } from "@/shared/ui";

export const TEAM = [
  { id: "1", name: "Annie Fernandes", role: "admin" },
  { id: "2", name: "John Mathew", role: "ae" },
  { id: "3", name: "Priya Raman", role: "sdr" },
  { id: "4", name: "Yash Kulkarni", role: "sdr" },
  { id: "5", name: "Raghav Iyer", role: "marketing" },
];

export interface GalleryProspect {
  id: string;
  name: string;
  title: string;
  company: string;
  status: { label: string; color: TagColor };
  owner: string | null;
  calls: number;
  touched: string;
}

const STATUSES: GalleryProspect["status"][] = [
  { label: "New", color: "gray" },
  { label: "Contacted", color: "blue" },
  { label: "Meeting booked", color: "purple" },
  { label: "Qualified", color: "green" },
  { label: "Not now", color: "amber" },
];

const PEOPLE = [
  ["Meera Shah", "VP Revenue Operations", "Northwind"],
  ["Daniel Okafor", "Head of Sales", "Fabrikam"],
  ["Sofia Lindqvist", "Director, RevOps", "Contoso"],
  ["Arjun Menon", "CRO", "Tailspin Toys"],
  ["Hannah Brooks", "Sales Enablement Lead", "Litware"],
  ["Kenji Watanabe", "VP Sales", "Adventure Works"],
  ["Lucía Romero", "GTM Systems Manager", "Proseware"],
  ["Tom Becker", "Head of Partnerships", "Wingtip"],
];

export const PROSPECTS: GalleryProspect[] = PEOPLE.map(([name, title, company], index) => ({
  id: String(index + 1),
  name,
  title,
  company,
  status: STATUSES[index % STATUSES.length],
  owner: index % 3 === 2 ? null : TEAM[(index % 4) + 1].name,
  calls: (index * 3) % 7,
  touched: ["2h ago", "yesterday", "3 days ago", "last week"][index % 4],
}));

export const STAGES = [
  { value: "discovery", label: "Discovery", color: "gray" as TagColor },
  { value: "demo", label: "Demo scheduled", color: "blue" as TagColor },
  { value: "proposal", label: "Proposal", color: "purple" as TagColor },
  { value: "negotiation", label: "Negotiation", color: "amber" as TagColor },
  { value: "won", label: "Closed won", color: "green" as TagColor },
];
