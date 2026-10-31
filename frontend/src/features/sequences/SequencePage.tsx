import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { useGetSequenceDetail } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Page, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui";
import { Builder } from "./Builder";
import { DraftBanner } from "./DraftBanner";
import { EnrollDialog } from "./EnrollDialog";
import { PeopleTab } from "./PeopleTab";
import { ResultsTab } from "./ResultsTab";
import { SequenceHeader } from "./SequenceHeader";
import { SettingsTab } from "./SettingsTab";
import { useDraftSteps } from "./useDraftSteps";

const TABS = ["steps", "people", "results", "settings"] as const;
type Tab = (typeof TABS)[number];

function SequenceView({ detail }: { detail: SequenceDetail }) {
  const [params, setParams] = useSearchParams();
  const [enrolling, setEnrolling] = useState(false);
  const draft = useDraftSteps(detail);
  const raw = params.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "steps";
  const open = (next: string) =>
    setParams(
      (current) => {
        const copy = new URLSearchParams(current);
        if (next === "steps") copy.delete("tab");
        else copy.set("tab", next);
        return copy;
      },
      { replace: true },
    );
  const total = Object.values(detail.people).reduce((sum, count) => sum + (count ?? 0), 0);

  return (
    <Page>
      <SequenceHeader detail={detail} draft={draft} onEnroll={() => setEnrolling(true)} onSettings={() => open("settings")} />
      <Tabs value={tab} onValueChange={open} className="flex min-h-0 flex-1 flex-col">
        <TabsList className="px-4 md:px-6">
          <TabsTrigger value="steps">Steps</TabsTrigger>
          <TabsTrigger value="people">
            People {total ? <span className="text-xs text-fg-subtle tabular-nums">{formatNumber(total)}</span> : null}
          </TabsTrigger>
          <TabsTrigger value="results">Results</TabsTrigger>
          <TabsTrigger value="settings">Settings</TabsTrigger>
        </TabsList>
        <TabsContent value="steps" className="flex min-h-0 flex-1 flex-col">
          {detail.closed_to_new ? (
            <p role="note" className="mx-4 mt-3 rounded-md bg-warning-soft px-3 py-2 text-sm text-fg md:mx-6">
              This sequence sends on its own, so nobody new can join it. The people in it finish as they are. Copy it to make a reviewed one.
            </p>
          ) : null}
          <DraftBanner detail={detail} draft={draft} />
          <Builder detail={detail} draft={draft} onRules={() => open("settings")} />
        </TabsContent>
        <TabsContent value="people">
          <PeopleTab detail={detail} onEnroll={detail.status === "active" && !detail.closed_to_new ? () => setEnrolling(true) : undefined} />
        </TabsContent>
        <TabsContent value="results">
          <ResultsTab detail={detail} />
        </TabsContent>
        <TabsContent value="settings">
          <SettingsTab detail={detail} />
        </TabsContent>
      </Tabs>
      {enrolling ? <EnrollDialog sequence={{ id: detail.id, name: detail.name }} onClose={() => setEnrolling(false)} /> : null}
    </Page>
  );
}

/** One sequence: build its steps, see who's in it and how each step does, and set its own rules. */
export default function SequencePage() {
  const { id = "" } = useParams();
  const detail = useGetSequenceDetail(id);
  if (detail.isLoading) {
    return (
      <Page className="gap-4 p-4 md:p-6">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-7 w-72" />
        <div className="mx-auto flex w-full max-w-xl flex-col gap-4 pt-6">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-20" />
          ))}
        </div>
      </Page>
    );
  }
  if (detail.error || !detail.data) {
    const missing = isApiError(detail.error) && detail.error.status === 404;
    return (
      <Page className="justify-center">
        {missing ? (
          <EmptyState
            title="Sequence not found"
            description="It may be private to someone else, or it was deleted."
            action={
              <Button asChild>
                <Link to="/sequences">All sequences</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState title="Couldn't load this sequence" action={<Button onClick={() => void detail.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }
  return <SequenceView detail={detail.data} />;
}
