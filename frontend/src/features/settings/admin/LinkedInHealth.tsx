import { Linkedin } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetLinkedinSendSettings } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { formatDateTime } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

const WHAT_LINKEDIN_SHOWED: Record<string, string> = {
  captcha: "a CAPTCHA",
  warning: "a warning",
  restricted: "a restricted-account notice",
  limit_page: "its weekly invitation limit",
  failures: "several failed sends in a row",
};

/** What LinkedIn showed a rep, in plain words. */
function warningWords(name: string, type: string): string {
  return `LinkedIn showed ${name} ${WHAT_LINKEDIN_SHOWED[type] ?? "a warning"}`;
}

/** What LinkedIn showed reps this week, for admins only. Information only: the rep isn't told. Nothing at all when there's nothing to say. */
export function LinkedInHealth() {
  const query = useGetLinkedinSendSettings({ query: { refetchInterval: 60_000 } });
  const people = (query.data?.people ?? []).filter((person) => person.warnings.length);
  if (!people.length) return null;
  return (
    <SettingsCard
      title="LinkedIn warnings this week"
      icon={<Linkedin aria-hidden className="size-4 text-fg-muted" />}
      status={<Tag color="amber">{`${people.length} ${people.length === 1 ? "rep" : "reps"}`}</Tag>}
      description="What LinkedIn showed a rep's browser, for information. The rep isn't told."
      actions={
        <Link to="/settings/agents" className="text-sm text-accent hover:underline">
          Settings
        </Link>
      }
    >
      <ul className="divide-y divide-line-subtle">
        {people.map((person) => (
          <li key={person.user.id} className="px-4 py-2 text-sm">
            {person.warnings.map((warning) => (
              <p key={`${warning.type}-${warning.at}`} className="text-xs break-words text-fg-muted">
                {`${warningWords(person.user.name, warning.type)}, ${formatDateTime(warning.at)}`}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </SettingsCard>
  );
}
