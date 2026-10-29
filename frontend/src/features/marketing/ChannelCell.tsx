import { Tag } from "@/shared/ui";

/** A record's marketing channel in a list, or a dash when it has none. */
export function ChannelCell({ label }: { label: string }) {
  if (!label) return <span className="text-fg-subtle">—</span>;
  return (
    <Tag color="gray" className="max-w-full truncate" title={label}>
      {label}
    </Tag>
  );
}
