import { Suspense } from "react";

import { Notepad } from "@/components/notepad/Notepad";
import { AppShell } from "@/components/shell/AppShell";
import { Skeleton } from "@/components/ui/skeleton";

function NotepadFallback() {
  return (
    <div className="flex flex-1 flex-col p-5 space-y-4">
      <Skeleton className="h-10 w-64" />
      <div className="grid flex-1 gap-4 lg:grid-cols-2">
        <Skeleton className="h-96 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    </div>
  );
}

export default async function MeetingDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const meetingId = Number(id);

  return (
    <AppShell fullHeight>
      <Suspense fallback={<NotepadFallback />}>
        <Notepad meetingId={meetingId} />
      </Suspense>
    </AppShell>
  );
}
