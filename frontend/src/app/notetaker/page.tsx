import { Bot } from "lucide-react";

import { AppShell } from "@/components/shell/AppShell";
import { ComingSoon } from "@/components/shell/ComingSoon";

const NOTETAKER_FEATURES = [
  {
    name: "Live meeting bot",
    detail: "Auto-join Zoom, Google Meet, and Microsoft Teams calls.",
  },
  {
    name: "Real-time speech-to-text",
    detail: "Live diarized audio capture and streaming transcription.",
  },
  {
    name: "Auto-join rules",
    detail: "Configurable calendar filters for internal vs external calls.",
  },
  {
    name: "Post-call audio archive",
    detail: "Recorded media stream attached automatically to each notepad.",
  },
];

export default function NotetakerPage() {
  return (
    <AppShell>
      <ComingSoon
        icon={Bot}
        title="Live Notetaker"
        description="Live meeting capture and real-time audio transcription are coming soon. In this build, create meetings by pasting or uploading .txt, .vtt, or .json transcripts."
        items={NOTETAKER_FEATURES}
      />
    </AppShell>
  );
}
