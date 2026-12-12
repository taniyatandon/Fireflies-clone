import { Plug } from "lucide-react";

import { AppShell } from "@/components/shell/AppShell";
import { ComingSoon } from "@/components/shell/ComingSoon";

const PLANNED_INTEGRATIONS = [
  {
    name: "Zoom",
    detail: "Automatic cloud recording sync and live bot attendance.",
  },
  {
    name: "Google Meet",
    detail: "Calendar-triggered joining and participant metadata sync.",
  },
  {
    name: "Google Calendar",
    detail: "Upcoming call schedule detection and title matching.",
  },
  {
    name: "Slack",
    detail: "Post meeting summaries and action items to team channels.",
  },
  {
    name: "Notion",
    detail: "Sync meeting notes and chapter outlines to workspace docs.",
  },
  {
    name: "HubSpot & Salesforce CRM",
    detail: "Log discovery call notes and follow-ups to deal records.",
  },
];

export default function IntegrationsPage() {
  return (
    <AppShell>
      <ComingSoon
        icon={Plug}
        title="Integrations"
        description="Third-party conferencing, calendar, messaging, and CRM connectors are not enabled in this local post-meeting workspace build."
        items={PLANNED_INTEGRATIONS}
      />
    </AppShell>
  );
}
