import { useState } from "react";

import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";
import { useClaimActions, useCompetitors } from "./claimsApi";

/** Add a competitor claim. It starts as a draft that can't be used: the product reviewer or an admin approves it once it has its source. It ends six months after it was seen unless you set a date. Nothing is sent. */
export function NewClaimDialog({ onClose, onMade }: { onClose: () => void; onMade: (id: string) => void }) {
  const { create } = useClaimActions();
  const competitors = useCompetitors();
  const [competitor, setCompetitor] = useState("");
  const [claim, setClaim] = useState("");
  const [source, setSource] = useState("");
  const [evidence, setEvidence] = useState("");
  const [seen, setSeen] = useState("");
  const [expires, setExpires] = useState("");
  const [tried, setTried] = useState(false);
  const problem = !competitor.trim() ? "Say which competitor" : !claim.trim() ? "Write the claim as it may be printed" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      const made = await create.mutateAsync({
        competitor: competitor.trim(),
        claim: claim.trim(),
        ...(source.trim() ? { source_url: source.trim() } : {}),
        ...(evidence.trim() ? { evidence: evidence.trim() } : {}),
        ...(seen ? { seen_on: seen } : {}),
        ...(expires ? { expires_on: expires } : {}),
      });
      toast.success("Claim added");
      onMade(made.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The claim wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="Add a competitor claim"
      description="A statement we may print about a competitor, with where it was seen. It can't go into content until it is approved."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={() => void save()}>
            Save
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <Field label="Competitor" hint="Type it once; it is offered next time.">
          <Input list="competitor-names" value={competitor} onChange={(event) => setCompetitor(event.target.value)} placeholder="Rival Co" />
          <datalist id="competitor-names">
            {(competitors.data ?? []).map((name) => (
              <option key={name} value={name} />
            ))}
          </datalist>
        </Field>
        <Field label="The claim, as it may be printed">
          <Input maxLength={500} value={claim} onChange={(event) => setClaim(event.target.value)} placeholder="Rival Co charges per seat" />
        </Field>
        <Field label="Source (needed to approve)" hint="The page or pricing sheet it was seen on.">
          <Input value={source} onChange={(event) => setSource(event.target.value)} placeholder="https://rival.example/pricing" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Seen on (optional)" hint="Today when empty.">
            <Input type="date" value={seen} onChange={(event) => setSeen(event.target.value)} />
          </Field>
          <Field label="Ends on (optional)" hint="Six months after it was seen when empty.">
            <Input type="date" value={expires} onChange={(event) => setExpires(event.target.value)} />
          </Field>
        </div>
        <Field label="What the page showed (optional)">
          <Textarea rows={2} value={evidence} onChange={(event) => setEvidence(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
