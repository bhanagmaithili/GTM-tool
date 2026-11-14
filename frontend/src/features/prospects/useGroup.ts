import { usePreference } from "@/shared/session/preferences";

export type Group = "people" | "account" | "accounts";

/** How Prospects is laid out: people one per row, people under each account, or the Accounts list. Remembered per person. */
export function useGroup(): [Group, (group: Group) => void] {
  const [older, setOlder] = usePreference<boolean>("prospects.group_by_account", false);
  const [chosen, setChosen] = usePreference<Group | null>("prospects.group", null);
  const group: Group = chosen ?? (older ? "account" : "people");
  return [
    group,
    (next) => {
      setChosen(next);
      setOlder(next === "account");
    },
  ];
}

export const GROUPS: { value: Group; label: string }[] = [
  { value: "people", label: "People" },
  { value: "account", label: "By account" },
  { value: "accounts", label: "Accounts" },
];
