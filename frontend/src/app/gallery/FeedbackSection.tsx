import { SearchX } from "lucide-react";

import { Badge, Button, EmptyState, ErrorState, Kbd, Skeleton, Spinner, Tag, toast, type BadgeTone, type TagColor } from "@/shared/ui";
import { Row, Section, Stage } from "./parts";

const COLORS: TagColor[] = ["gray", "blue", "green", "amber", "red", "purple", "pink", "teal", "orange"];
const TONES: BadgeTone[] = ["neutral", "accent", "success", "warning", "danger", "info"];

export function FeedbackSection() {
  return (
    <Section id="feedback" title="Feedback" description="Tags carry a value from a list; badges carry meaning. Loading, empty and error states each say what to do next.">
      <Row label="Tag" hint="by colour, with a dot">
        {COLORS.map((color) => (
          <Tag key={color} color={color}>
            {color}
          </Tag>
        ))}
        {COLORS.slice(0, 4).map((color) => (
          <Tag key={`${color}-dot`} color={color} dot>
            {color}
          </Tag>
        ))}
      </Row>
      <Row label="Badge" hint="by meaning">
        {TONES.map((tone) => (
          <Badge key={tone} tone={tone}>
            {tone}
          </Badge>
        ))}
      </Row>
      <Row label="Spinner and Kbd">
        <Spinner />
        <Spinner className="size-5" />
        <span className="inline-flex items-center gap-1 text-fg-muted">
          Search <Kbd>⌘K</Kbd> · New <Kbd>C</Kbd> · Next <Kbd>J</Kbd>
        </span>
      </Row>
      <Row label="Skeleton" hint="the shape of what's coming">
        <Stage className="flex flex-col gap-3 p-4">
          <div className="flex items-center gap-3">
            <Skeleton className="size-9 rounded-full" />
            <div className="flex flex-1 flex-col gap-2">
              <Skeleton className="h-3.5 w-48" />
              <Skeleton className="h-3 w-32" />
            </div>
          </div>
          <Skeleton className="h-24" />
          <div className="grid grid-cols-3 gap-2">
            <Skeleton className="h-14" />
            <Skeleton className="h-14" />
            <Skeleton className="h-14" />
          </div>
        </Stage>
      </Row>
      <Row label="Toast" hint="bottom centre">
        <Button size="sm" onClick={() => toast.success("Deal moved to Proposal", { description: "The AE gets a heads-up." })}>
          Success
        </Button>
        <Button size="sm" onClick={() => toast.error("The next step didn't save")}>
          Error
        </Button>
        <Button size="sm" onClick={() => toast("Follow-up moved to tomorrow", { action: { label: "Undo", onClick: () => toast("Undone") } })}>
          With undo
        </Button>
        <Button size="sm" onClick={() => toast.loading("Enriching 24 prospects…", { duration: 2500 })}>
          Loading
        </Button>
      </Row>
      <Row label="Empty state">
        <Stage>
          <EmptyState
            icon={SearchX}
            title="No prospects match these filters"
            description="Try removing a filter, or search everyone instead."
            action={<Button size="sm">Clear filters</Button>}
          />
        </Stage>
      </Row>
      <Row label="Error state">
        <Stage>
          <ErrorState title="Couldn't load this list" description="Nothing was changed. Try again in a moment." action={<Button size="sm">Try again</Button>} />
        </Stage>
      </Row>
    </Section>
  );
}
