import { Linkedin } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetLinkedinSendSettings } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

/** Reps LinkedIn has warned this week, and whose Watchtower is paused because of it. Nothing at all when there's nothing to say. */
export function LinkedInHealth() {
  const query = useGetLinkedinSendSettings({ query: { refetchInterval: 60_000 } });
  const people = (query.data?.people ?? []).filter((person) => person.paused_until || person.warnings.length);
  if (!people.length) return null;
  const paused = people.filter((person) => person.paused_until).length;
  return (
    <SettingsCard
      title="LinkedIn sending"
      icon={<Linkedin aria-hidden className="size-4 text-fg-muted" />}
      status={paused ? <Tag color="red">{`${paused} paused`}</Tag> : <Tag color="amber">Warnings this week</Tag>}
      description="Any warning from LinkedIn stops that rep's Watchtower for 24 hours. Their approved steps wait on the queue."
      actions={
        <Link to="/settings/agents" className="text-sm text-accent hover:underline">
          Settings
        </Link>
      }
    >
      <ul className="divide-y divide-line-subtle">
        {people.map((person) => (
          <li key={person.user.id} className="px-4 py-2 text-sm">
            <p className="font-medium text-fg">{person.user.name}</p>
            {person.paused_until ? <p className="text-xs text-fg-muted">{`Paused until ${formatDateTime(person.paused_until)}. ${person.pause_reason ?? ""}`}</p> : null}
            {person.warnings.map((warning) => (
              <p key={`${warning.type}-${warning.at}`} className="text-xs break-words text-fg-muted">
                {`${formatRelative(warning.at)}: ${warning.detail ?? warning.type.replace(/_/g, " ")}`}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </SettingsCard>
  );
}
