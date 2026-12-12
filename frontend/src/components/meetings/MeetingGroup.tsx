"use client";

import { MeetingRow } from "@/components/meetings/MeetingRow";
import type { MeetingListItem } from "@/types/api";

export function MeetingGroup({
  label,
  meetings,
  selectedMeetingId,
  onTopicClick,
  onDetails,
  onEdit,
  onDelete,
}: {
  label: string;
  meetings: MeetingListItem[];
  selectedMeetingId?: number | null;
  onTopicClick?: (topic: string) => void;
  onDetails: (meeting: MeetingListItem) => void;
  onEdit: (meeting: MeetingListItem) => void;
  onDelete: (meeting: MeetingListItem) => void;
}) {
  return (
    <section className="space-y-1.5">
      <div className="sticky top-0 z-10 flex items-center justify-between bg-background/95 py-1 backdrop-blur-xs">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          {label}
        </h2>
        <span className="text-xs text-muted-foreground">{meetings.length}</span>
      </div>

      <div className="divide-y divide-border overflow-hidden rounded-[10px] border border-border bg-card">
        {meetings.map((meeting) => (
          <MeetingRow
            key={meeting.id}
            meeting={meeting}
            isSelected={selectedMeetingId === meeting.id}
            onTopicClick={onTopicClick}
            onDetails={onDetails}
            onEdit={onEdit}
            onDelete={onDelete}
          />
        ))}
      </div>
    </section>
  );
}
