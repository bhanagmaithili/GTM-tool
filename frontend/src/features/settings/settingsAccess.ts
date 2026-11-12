import type { SectionInfo } from "./sections";

/** Admin tools open to admins, or to whoever holds the permission one names. The page and the search use the same rule. */
export function canOpenSection(section: SectionInfo, isAdmin: boolean, capabilities: string[]): boolean {
  return section.access !== "admin" || isAdmin || Boolean(section.capability && capabilities.includes(section.capability));
}
