import { Suspense } from "react";

import { MeetingList } from "@/components/meetings/MeetingList";
import { AppShell } from "@/components/shell/AppShell";
import { Skeleton } from "@/components/ui/skeleton";

function MeetingsFallback() {
  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <Skeleton className="h-8 w-44" />
      <Skeleton className="h-12 w-full rounded-[10px]" />
      <Skeleton className="h-24 w-full rounded-[10px]" />
      <Skeleton className="h-24 w-full rounded-[10px]" />
    </div>
  );
}

export default function MeetingsPage() {
  return (
    <AppShell>
      <Suspense fallback={<MeetingsFallback />}>
        <MeetingList />
      </Suspense>
    </AppShell>
  );
}
