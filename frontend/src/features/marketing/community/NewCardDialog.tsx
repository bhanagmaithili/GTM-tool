import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { RecordPicker, type PickedRecord } from "@/features/tasks/RecordPicker";
import { getGetCommunitySummaryQueryKey, getListCommunityCardsQueryKey, useCreateCommunityCard } from "@/shared/api/generated/community/community";
import type { TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { PLATFORMS } from "./cards";

type Platform = (typeof PLATFORMS)[number]["value"];

/** Add a thread someone should answer. The owner gets a Marketing task for it. Nothing is posted or sent from here. */
export function NewCardDialog({ onClose, team, meId }: { onClose: () => void; team: TeamMember[] | undefined; meId: string | undefined }) {
  const queryClient = useQueryClient();
  const create = useCreateCommunityCard();
  const [platform, setPlatform] = useState<Platform>("reddit");
  const [url, setUrl] = useState("");
  const [asker, setAsker] = useState("");
  const [question, setQuestion] = useState("");
  const [reply, setReply] = useState("");
  const [owner, setOwner] = useState(meId ?? "");
  const [account, setAccount] = useState<PickedRecord | null>(null);
  const [tried, setTried] = useState(false);
  const problem = !/^https?:\/\/\S+$/.test(url.trim()) ? "Paste the thread's web link" : question.trim().length < 3 ? "Say what the question is" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      await create.mutateAsync({
        data: {
          platform, thread_url: url.trim(), question: question.trim(),
          ...(asker.trim() ? { asked_by_name: asker.trim() } : {}), ...(reply.trim() ? { suggested_reply: reply.trim() } : {}),
          ...(owner ? { owner_id: owner } : {}), ...(account ? { account_id: account.id } : {}),
        },
      });
      toast.success("Card added");
      for (const key of [getListCommunityCardsQueryKey(), getGetCommunitySummaryQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The card wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="Add a community card"
      description="A question someone asked in a community. The owner gets a task. The CRM posts nothing."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={() => void save()}>
            Add the card
          </Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Where">
            <Select value={platform} onChange={(event) => setPlatform(event.target.value as Platform)}>
              {PLATFORMS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Who asked (optional)">
            <Input value={asker} onChange={(event) => setAsker(event.target.value)} placeholder="u/pm_jo" />
          </Field>
        </div>
        <Field label="Link to the thread">
          <Input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" inputMode="url" />
        </Field>
        <Field label="The question">
          <Textarea rows={3} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="How do we shorten implementation timelines?" />
        </Field>
        <Field label="Suggested reply (optional)">
          <Textarea rows={3} value={reply} onChange={(event) => setReply(event.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Who answers it">
            <Select value={owner} onChange={(event) => setOwner(event.target.value)}>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.id === meId ? `${person.name} (you)` : person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="About an account (optional)">
            <RecordPicker value={account} onChange={setAccount} types={["company"]} placeholder="An account, or leave empty" />
          </Field>
        </div>
      </form>
    </Dialog>
  );
}
