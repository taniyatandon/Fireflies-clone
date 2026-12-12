"use client";

import { FileUp } from "lucide-react";
import { useState } from "react";

import { DeleteMeetingDialog } from "@/components/meetings/DeleteMeetingDialog";
import { DetailsDrawer } from "@/components/meetings/DetailsDrawer";
import { EditMeetingDialog } from "@/components/meetings/EditMeetingDialog";
import { MeetingForm } from "@/components/meetings/MeetingForm";
import { MeetingRow } from "@/components/meetings/MeetingRow";
import { AppShell } from "@/components/shell/AppShell";
import { Skeleton } from "@/components/ui/skeleton";
import { useMeetingsQuery } from "@/hooks/use-meetings";
import type { MeetingListItem } from "@/types/api";

export default function UploadsPage() {
  const { data: uploadedMeetings = [], isLoading } = useMeetingsQuery({
    source: "upload",
  });

  const [detailsMeeting, setDetailsMeeting] = useState<MeetingListItem | null>(
    null,
  );
  const [editMeetingId, setEditMeetingId] = useState<number | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<MeetingListItem | null>(null);

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl space-y-6">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <FileUp className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-foreground">
              Uploads & Imports
            </h1>
            <p className="text-xs text-muted-foreground">
              Create meetings from pasted text or .txt, .vtt, and .json files
            </p>
          </div>
        </div>

        <div className="rounded-[10px] border border-border bg-card p-5">
          <h2 className="mb-4 text-sm font-semibold text-foreground">
            Import a transcript
          </h2>
          <MeetingForm defaultChannel="uploads" />
        </div>

        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Uploaded meetings ({uploadedMeetings.length})
            </h2>
          </div>

          {isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-16 w-full rounded-[10px]" />
              <Skeleton className="h-16 w-full rounded-[10px]" />
            </div>
          ) : uploadedMeetings.length === 0 ? (
            <div className="rounded-[10px] border border-border bg-card px-6 py-10 text-center text-sm text-muted-foreground">
              No uploaded meetings yet. Use the form above to import your first
              transcript.
            </div>
          ) : (
            <div className="divide-y divide-border overflow-hidden rounded-[10px] border border-border bg-card">
              {uploadedMeetings.map((meeting) => (
                <MeetingRow
                  key={meeting.id}
                  meeting={meeting}
                  onDetails={(m) => setDetailsMeeting(m)}
                  onEdit={(m) => setEditMeetingId(m.id)}
                  onDelete={(m) => setDeleteTarget(m)}
                />
              ))}
            </div>
          )}
        </section>
      </div>

      <DetailsDrawer
        meeting={detailsMeeting}
        open={detailsMeeting !== null}
        onOpenChange={(open) => {
          if (!open) setDetailsMeeting(null);
        }}
      />

      <EditMeetingDialog
        meetingId={editMeetingId}
        open={editMeetingId !== null}
        onOpenChange={(open) => {
          if (!open) setEditMeetingId(null);
        }}
      />

      <DeleteMeetingDialog
        meetingId={deleteTarget?.id ?? null}
        meetingTitle={deleteTarget?.title ?? ""}
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
      />
    </AppShell>
  );
}
