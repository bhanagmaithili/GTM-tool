import { ExternalLink } from "lucide-react";

import { Button, Card, CardBody, CardHeader } from "@/shared/ui";
import { CRM_URL } from "../config";

/** Signed out: nothing to set up, just the CRM. Being signed in there signs the extension in within seconds. */
export function Connect() {
  return (
    <Card>
      <CardHeader title="Get started" />
      <CardBody className="flex flex-col gap-3">
        <p className="text-sm text-fg">There's nothing to sign in to here. Sign in to the CRM in any tab and this signs itself in; sign out of the CRM and it signs out too.</p>
        <ul className="list-disc pl-5 text-sm text-fg-muted">
          <li>On LinkedIn: who owns a person or company, and one tap to log your LinkedIn steps.</li>
          <li>On a company's website: its account, or add it.</li>
          <li>Job posts and news, saved as buying signals.</li>
        </ul>
        <div className="flex justify-end">
          <Button size="sm" variant="primary" onClick={() => void chrome.tabs.create({ url: CRM_URL })}>
            Open the CRM <ExternalLink />
          </Button>
        </div>
      </CardBody>
    </Card>
  );
}
