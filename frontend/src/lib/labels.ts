/**
 * Display text for stored enum values ("c_level", "not_interested",
 * "meeting_booked") that otherwise leak into the UI as raw snake_case.
 * Use for values without a hand-written label map.
 */
const ACRONYMS: Record<string, string> = {
  ae: "AE",
  sdr: "SDR",
  vp: "VP",
  ceo: "CEO",
  cfo: "CFO",
  cto: "CTO",
  coo: "COO",
  cio: "CIO",
  dnc: "DNC",
  mql: "MQL",
  sql: "SQL",
  icp: "ICP",
  poc: "POC",
  msa: "MSA",
  nda: "NDA",
  roi: "ROI",
  crm: "CRM",
  hr: "HR",
  it: "IT",
  us: "US",
  uk: "UK",
  eu: "EU",
  apac: "APAC",
  emea: "EMEA",
};

const SPECIAL: Record<string, string> = {
  c_level: "C-level",
};

export function humanizeEnum(value: string | null | undefined): string {
  if (!value) return "";
  const key = value.trim();
  if (!key) return "";
  if (SPECIAL[key.toLowerCase()]) return SPECIAL[key.toLowerCase()];
  // Leave values that are already display text ("Demo Scheduled") alone.
  if (!/^[a-z0-9]+([_-][a-z0-9]+)*$/.test(key)) return key;
  const words = key.split(/[_-]+/).map((word) => ACRONYMS[word] ?? word);
  const [first, ...rest] = words;
  const head = first === first.toUpperCase() ? first : first.charAt(0).toUpperCase() + first.slice(1);
  return [head, ...rest].join(" ");
}
