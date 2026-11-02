import { Tag, Tooltip } from "@/shared/ui";
import { roleOf } from "./agentFields";
import { flagInfo, flagsOf, type FlagFields } from "./flags";

/** The part they play at the account, as prospecting says; blank rather than guessed. */
export function BuyingRoleTag({ value }: { value: string | null | undefined }) {
  const role = roleOf(value);
  if (!role) return null;
  return <Tag color={role.color}>{role.label}</Tag>;
}

/** The row's or header's one flag; the others are a hover away. */
export function TopFlag({ prospect, now, reviewer = false }: { prospect: FlagFields; now: Date; reviewer?: boolean }) {
  const [top, ...rest] = flagsOf(prospect, now, { reviewer });
  if (!top) return null;
  const info = flagInfo(top, prospect);
  const hint = [info.hint, ...rest.map((key) => `${flagInfo(key, prospect).label}: ${flagInfo(key, prospect).hint}`)].join(" ");
  return (
    <Tooltip content={hint}>
      <span className="shrink-0">
        <Tag color={info.color}>{info.label}</Tag>
      </span>
    </Tooltip>
  );
}
