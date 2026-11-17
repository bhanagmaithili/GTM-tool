import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { referenceMarketing } from "@/features/advocacy/referenceApi";
import { Button, Field, Input, Textarea, toast } from "@/shared/ui";

/** Ask for a reference for a prospect. Candidates are proposed (or ranked here); nobody is contacted until the customer's account owner approves. */
export function RequestForm() {
  const queryClient = useQueryClient();
  const [need, setNeed] = useState("");
  const [industry, setIndustry] = useState("");
  const [region, setRegion] = useState("");
  const [useCase, setUseCase] = useState("");
  const create = useMutation({
    mutationFn: () => referenceMarketing.create({ need: need.trim(), industry: industry.trim() || null, region: region.trim() || null, use_case: useCase.trim() || null }),
    onSuccess: () => {
      setNeed("");
      void queryClient.invalidateQueries({ queryKey: ["reference-requests"] });
      void queryClient.invalidateQueries({ queryKey: ["reference-tally"] });
    },
    onError: () => toast.error("The request wasn't made. Check what it needs to speak to and try again."),
  });
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (need.trim().length >= 3) create.mutate();
      }}
    >
      <Field label="What the prospect needs a reference to speak to">
        <Textarea value={need} onChange={(event) => setNeed(event.target.value)} rows={2} placeholder="A bank that moved off spreadsheets in under a quarter" />
      </Field>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Industry">
          <Input value={industry} onChange={(event) => setIndustry(event.target.value)} />
        </Field>
        <Field label="Region">
          <Input value={region} onChange={(event) => setRegion(event.target.value)} />
        </Field>
        <Field label="Use case">
          <Input value={useCase} onChange={(event) => setUseCase(event.target.value)} />
        </Field>
      </div>
      <div>
        <Button type="submit" disabled={need.trim().length < 3 || create.isPending}>
          Request reference
        </Button>
      </div>
    </form>
  );
}
