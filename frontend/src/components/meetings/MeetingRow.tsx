"use client";

import {
  Clock,
  Copy,
  Download,
  Info,
  MoreHorizontal,
  Pencil,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { SourceIcon } from "@/components/meetings/SourceIcon";
import { Avatar, AvatarFallback, AvatarGroup } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { formatDuration, formatTimeOfDay, getInitials } from "@/lib/time";
import { downloadMeetingExport } from "@/services/meetings.service";
import type { MeetingListItem } from "@/types/api";
import { cn } from "cn";

export function MeetingRow({
  meeting,
  isSelected = false,
  onTopicClick,
  onDetails,
  onEdit,
  onDelete,
}: {
  meeting: MeetingListItem;
  isSelected?: boolean;
  onTopicClick?: (topic: string) => void;
  onDetails: (meeting: MeetingListItem) => void;
  onEdit: (meeting: MeetingListItem) => void;
  onDelete: (meeting: MeetingListItem) => void;
}) {
  const handleCopyLink = async () => {
    const url = `${window.location.origin}/meetings/${meeting.id}`;
    try {
      await navigator.clipboard.writeText(url);
      toast.success("Meeting link copied to clipboard.");
    } catch {
      toast.error("Could not copy link.");
    }
  };

  const handleDownload = async (format: "md" | "txt") => {
    try {
      await downloadMeetingExport(meeting.id, format);
      toast.success(`Downloaded ${format.toUpperCase()} export.`);
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Failed to export meeting.",
      );
    }
  };

  const visibleParticipants = meeting.participants.slice(0, 4);
  const extraCount = Math.max(0, meeting.participants.length - 4);
  const participantSummary =
    meeting.participants.length <= 2
      ? meeting.participants.map((p) => p.name).join(", ")
      : `${meeting.participants[0]?.name ?? ""} +${meeting.participants.length - 1}`;

  return (
    <div
      className={cn(
        "group flex flex-col gap-2 px-4 py-3 transition-colors sm:flex-row sm:items-center sm:justify-between sm:gap-4",
        isSelected
          ? "bg-accent/70 ring-1 ring-inset ring-ring/30"
          : "hover:bg-muted/60",
      )}
    >
      <div className="flex min-w-0 flex-1 items-start gap-3">
        <div className="mt-0.5">
          <SourceIcon source={meeting.source} />
        </div>

        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={`/meetings/${meeting.id}`}
              className="truncate text-sm font-semibold text-foreground transition-colors group-hover:text-accent-foreground"
            >
              {meeting.title}
            </Link>
            <Badge
              variant="secondary"
              className="bg-muted text-muted-foreground font-normal text-[11px]"
            >
              #{meeting.channel.name}
            </Badge>
            {meeting.host_name && !meeting.hosted_by_me && (
              <Badge className="bg-accent text-accent-foreground hover:bg-accent font-normal text-[11px]">
                Shared
              </Badge>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
            <span>{formatTimeOfDay(meeting.started_at)}</span>
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3 w-3" />
              {formatDuration(meeting.duration_seconds)}
            </span>
            <span>Host: {meeting.host_name ?? "Unknown"}</span>
            {participantSummary && (
              <span className="hidden md:inline text-muted-foreground">
                · {participantSummary}
              </span>
            )}
          </div>

          {meeting.overview_preview && (
            <p className="line-clamp-1 text-xs text-muted-foreground">
              {meeting.overview_preview}
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 pl-10 sm:justify-end sm:pl-0">
        {meeting.topics.length > 0 && (
          <div className="hidden flex-wrap items-center gap-1 xl:flex">
            {meeting.topics.slice(0, 2).map((topic) => (
              <button
                key={topic}
                type="button"
                onClick={() => onTopicClick?.(topic)}
                className="rounded-md border border-border bg-muted/50 px-2 py-0.5 text-[11px] text-muted-foreground transition-colors hover:border-ring/40 hover:bg-accent hover:text-accent-foreground"
              >
                {topic}
              </button>
            ))}
          </div>
        )}

        <div className="flex items-center gap-2">
          <AvatarGroup className="-space-x-1 *:data-[slot=avatar]:ring-2 *:data-[slot=avatar]:ring-card">
            {visibleParticipants.map((p) => (
              <Avatar key={p.id} size="sm" title={p.name}>
                <AvatarFallback
                  style={{ backgroundColor: p.avatar_color }}
                  className="text-[9px] font-semibold text-white"
                >
                  {getInitials(p.name)}
                </AvatarFallback>
              </Avatar>
            ))}
          </AvatarGroup>
          {extraCount > 0 && (
            <span className="text-xs text-muted-foreground">+{extraCount}</span>
          )}
        </div>

        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`Actions for ${meeting.title}`}
                className="text-muted-foreground hover:text-foreground"
              />
            }
          >
            <MoreHorizontal className="h-4 w-4" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-48">
            <DropdownMenuItem onClick={() => onDetails(meeting)}>
              <Info className="h-4 w-4 text-muted-foreground" />
              <span>Details</span>
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => onEdit(meeting)}>
              <Pencil className="h-4 w-4 text-muted-foreground" />
              <span>Rename / edit</span>
            </DropdownMenuItem>
            <DropdownMenuItem onClick={handleCopyLink}>
              <Copy className="h-4 w-4 text-muted-foreground" />
              <span>Copy link</span>
            </DropdownMenuItem>
            <DropdownMenuSub>
              <DropdownMenuSubTrigger>
                <Download className="h-4 w-4 text-muted-foreground" />
                <span>Download</span>
              </DropdownMenuSubTrigger>
              <DropdownMenuSubContent>
                <DropdownMenuItem onClick={() => handleDownload("md")}>
                  Markdown (.md)
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => handleDownload("txt")}>
                  Plain text (.txt)
                </DropdownMenuItem>
              </DropdownMenuSubContent>
            </DropdownMenuSub>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              variant="destructive"
              onClick={() => onDelete(meeting)}
            >
              <Trash2 className="h-4 w-4" />
              <span>Delete</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
}
