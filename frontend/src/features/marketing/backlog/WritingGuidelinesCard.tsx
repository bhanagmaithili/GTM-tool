import { GuidelineBox } from "./GuidelineBox";
import { useChannelGuidelines, useSaveChannelGuidelines } from "./guidelinesApi";

/** The channel's writing guideline in Channel settings. The key follows the person whose view it is, so it is read again when view-as changes. */
export function WritingGuidelinesCard({ channelId }: { channelId: string }) {
  const { data, error } = useChannelGuidelines(channelId);
  const save = useSaveChannelGuidelines(channelId);
  if (error) return <p className="text-sm text-danger">The writing guidelines could not be read: {error instanceof Error ? error.message : "try again"}</p>;
  if (!data) return <p className="text-sm text-fg-muted">Checking the writing guidelines…</p>;
  return (
    <GuidelineBox
      key={`${channelId}:${data.edited_at ?? ""}:${data.can_edit}`}
      title="Writing guidelines for this channel"
      help="How the agents should write for this channel. They are sent along with the house style (Marketing > Sequences) once an admin switches the sending on there. Approved facts, client permissions and competitor claims stay hard limits and win over any style."
      guideline={data}
      save={(text) => save.mutateAsync(text)}
      saving={save.isPending}
      editors="Its owner, a Marketing head or an admin"
    />
  );
}
