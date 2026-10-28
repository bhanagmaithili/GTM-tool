import { Download, KanbanSquare, Plus } from "lucide-react";
import { useState } from "react";

import {
  Avatar,
  Button,
  Card,
  CardBody,
  CardHeader,
  IconMark,
  KeyValue,
  PageHeader,
  Person,
  SourceNote,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/shared/ui";
import { Row, Section, Stage } from "./parts";

const SIZES = ["xs", "sm", "md", "lg", "xl"] as const;

export function LayoutSection() {
  const [tab, setTab] = useState("overview");
  return (
    <Section id="layout" title="Layout" description="Page headers, toolbars, cards and record panels share one 4px rhythm and the same 24px page gutter.">
      <Row label="Page header" className="items-stretch">
        <Stage>
          <PageHeader
            icon={
              <IconMark>
                <KanbanSquare />
              </IconMark>
            }
            title="Pipeline"
            meta="128"
            description="Every open deal, by stage."
            actions={
              <>
                <Button size="sm">
                  <Download /> Export
                </Button>
                <Button size="sm" variant="primary">
                  <Plus /> New deal
                </Button>
              </>
            }
          />
        </Stage>
      </Row>
      <Row label="Tabs" hint="the underline slides">
        <Stage className="px-4">
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList className="-mx-4 px-4">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
              <TabsTrigger value="calls">Calls</TabsTrigger>
              <TabsTrigger value="outreach">Outreach</TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
            </TabsList>
            {["overview", "activity", "calls", "outreach", "history"].map((value) => (
              <TabsContent key={value} value={value} className="py-4 text-sm text-fg-muted">
                The {value} tab.
              </TabsContent>
            ))}
          </Tabs>
        </Stage>
      </Row>
      <Row label="Card" className="items-stretch">
        <div className="grid w-full gap-3 md:grid-cols-2">
          <Card>
            <CardHeader title="Details" actions={<Button size="xs" variant="ghost">Edit</Button>} />
            <CardBody>
              <dl className="flex flex-col">
                <KeyValue label="Owner">
                  <Person name="John Mathew" />
                </KeyValue>
                <KeyValue label="SDR">
                  <Person name={null} />
                </KeyValue>
                <KeyValue label="Industry">
                  <span className="inline-flex items-center gap-2">
                    Software <SourceNote mark={{ source: "apollo", at: "2026-10-20T10:00:00Z" }} />
                  </span>
                </KeyValue>
                <KeyValue label="Phone">
                  <span className="inline-flex items-center gap-2">
                    +91 98450 12345 <SourceNote mark={{ source: "manual" }} />
                  </span>
                </KeyValue>
              </dl>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="A card with a long body" />
            <CardBody className="text-sm text-fg-muted">
              Cards group related fields on a record. They sit on the page surface with a hairline border, and only lift on hover when the whole card is clickable.
            </CardBody>
          </Card>
        </div>
      </Row>
      <Row label="Avatar" hint="people round, companies square">
        {SIZES.map((size) => (
          <Avatar key={size} name="Priya Raman" size={size} />
        ))}
        {SIZES.map((size) => (
          <Avatar key={`${size}-co`} name="Northwind" size={size} shape="square" />
        ))}
        <Avatar name={null} />
      </Row>
      <Row label="Person">
        <Person name="Annie Fernandes" />
        <Person name="Raghav Iyer" size="md" />
        <Person name={null} />
      </Row>
    </Section>
  );
}
