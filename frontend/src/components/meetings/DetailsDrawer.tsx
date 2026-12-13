"use client";

import { ArrowUpRight, Calendar, Clock, Copy, Download, Hash, Users } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { SourceIcon } from "@/components/meetings/SourceIcon";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { formatDuration, formatFullDateTime, getInitials } from "@/lib/time";
import { downloadMeetingExport } from "@/services/meetings.service";
import type { MeetingListItem } from "@/types/api";

export function DetailsDrawer({
  meeting,
  open,
  onOpenChange,
}: {
  meeting: MeetingListItem | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  if (!meeting) return null;

  const handleCopyLink = async () => {
    const url = `${window.location.origin}/meetings/${meeting.id}`;
    try {
      await navigator.clipboard.writeText(url);
      toast.success("Meeting link copied to clipboard.");
    } catch {
      toast.error("Could not copy link.");
    }
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        tabIndex={-1}
        className="w-full sm:max-w-md overflow-y-auto focus:outline-none"
      >
        <SheetHeader tabIndex={0} className="focus:outline-none">
          <div className="flex items-center gap-2">
            <SourceIcon source={meeting.source} showLabel />
          </div>
          <SheetTitle className="pt-1 text-base">{meeting.title}</SheetTitle>
          <SheetDescription>Meeting metadata and participants</SheetDescription>
        </SheetHeader>

        <div className="space-y-5 px-4 pb-6 text-sm">
          <div className="space-y-2.5 rounded-lg border border-border bg-muted/60 p-3 text-xs">
            <div className="flex items-center gap-2 text-foreground">
              <Calendar className="h-3.5 w-3.5 text-muted-foreground" />
              <span>{formatFullDateTime(meeting.started_at)}</span>
            </div>
            <div className="flex items-center gap-2 text-foreground">
              <Clock className="h-3.5 w-3.5 text-muted-foreground" />
              <span>Duration: {formatDuration(meeting.duration_seconds)}</span>
            </div>
            <div className="flex items-center gap-2 text-foreground">
              <Hash className="h-3.5 w-3.5 text-muted-foreground" />
              <span>Channel: {meeting.channel.name}</span>
            </div>
            <div className="flex items-center gap-2 text-foreground">
              <Users className="h-3.5 w-3.5 text-muted-foreground" />
              <span>
                Host: {meeting.host_name ?? "Unknown"} · Created by:{" "}
                {meeting.created_by}
              </span>
            </div>
          </div>

          {meeting.overview_preview && (
            <div className="space-y-1.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Summary preview
              </p>
              <p className="text-sm leading-relaxed text-foreground">
                {meeting.overview_preview}
              </p>
            </div>
          )}

          <Separator className="bg-border" />

          <div className="space-y-2">
            <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <Users className="h-3.5 w-3.5" />
              Participants ({meeting.participants.length})
            </p>
            <div className="space-y-2">
              {meeting.participants.map((p) => (
                <div
                  key={p.id}
                  className="flex items-center justify-between rounded-lg border border-border px-2.5 py-2"
                >
                  <div className="flex items-center gap-2.5">
                    <Avatar size="sm">
                      <AvatarFallback
                        style={{ backgroundColor: p.avatar_color }}
                        className="text-[10px] font-medium text-white"
                      >
                        {getInitials(p.name)}
                      </AvatarFallback>
                    </Avatar>
                    <span className="text-sm font-medium text-foreground">
                      {p.name}
                    </span>
                  </div>
                  {meeting.host_name && p.name === meeting.host_name && (
                    <Badge className="bg-accent text-accent-foreground hover:bg-accent text-[11px] font-normal">
                      Host
                    </Badge>
                  )}
                </div>
              ))}
            </div>
          </div>

          {meeting.topics.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Topics
              </p>
              <div className="flex flex-wrap gap-1.5">
                {meeting.topics.map((topic) => (
                  <Badge
                    key={topic}
                    variant="secondary"
                    className="bg-muted text-foreground font-normal"
                  >
                    {topic}
                  </Badge>
                ))}
              </div>
            </div>
          )}

          <div className="flex flex-col gap-2 pt-2">
            <Button
              nativeButton={false}
              render={<Link href={`/meetings/${meeting.id}`} />}
              className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
            >
              Open in notepad
              <ArrowUpRight className="ml-1.5 h-4 w-4" />
            </Button>
            <div className="grid grid-cols-2 gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={handleCopyLink}
                className="border-border"
              >
                <Copy className="mr-1.5 h-3.5 w-3.5" />
                Copy link
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => downloadMeetingExport(meeting.id, "md")}
                className="border-border"
              >
                <Download className="mr-1.5 h-3.5 w-3.5" />
                Export MD
              </Button>
            </div>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
