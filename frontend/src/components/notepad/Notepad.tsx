"use client";

import {
  AlertCircle,
  ArrowLeft,
  Calendar,
  Clock,
  Copy,
  Download,
  Info,
  MoreHorizontal,
  Pencil,
  RefreshCw,
  Share2,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DeleteMeetingDialog } from "@/components/meetings/DeleteMeetingDialog";
import { DetailsDrawer } from "@/components/meetings/DetailsDrawer";
import { EditMeetingDialog } from "@/components/meetings/EditMeetingDialog";
import { ShareDialog } from "@/components/meetings/ShareDialog";
import { SourceIcon } from "@/components/meetings/SourceIcon";
import { SummaryPane } from "@/components/notepad/SummaryPane";
import { TranscriptPane } from "@/components/notepad/TranscriptPane";
import { usePlayback } from "@/components/notepad/usePlayback";
import { Avatar, AvatarFallback, AvatarGroup } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { useMeetingDetailQuery } from "@/hooks/use-meetings";
import { formatDuration, formatFullDateTime, getInitials } from "@/lib/time";
import { downloadMeetingExport } from "@/services/meetings.service";
import type { MeetingListItem } from "@/types/api";

export function Notepad({ meetingId }: { meetingId: number }) {
  const router = useRouter();
  const searchParams = useSearchParams();

  const tParam = searchParams.get("t");
  const qParam = searchParams.get("q") ?? "";
  const initialSeekMs = tParam ? Number(tParam) : null;

  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [infoOpen, setInfoOpen] = useState(false);
  const [isDeleted, setIsDeleted] = useState(false);

  const { data: meeting, isLoading, isError, error, refetch } =
    useMeetingDetailQuery(isDeleted ? 0 : meetingId);

  const { playback, audioRef } = usePlayback({
    segments: meeting?.segments ?? [],
    chapters: meeting?.chapters ?? [],
    durationSeconds: meeting?.duration_seconds ?? 0,
    audioUrl: meeting?.audio_url ?? null,
    initialSeekMs,
  });

  const drawerMeeting: MeetingListItem | null = useMemo(() => {
    if (!meeting) return null;
    return {
      id: meeting.id,
      title: meeting.title,
      started_at: meeting.started_at,
      duration_seconds: meeting.duration_seconds,
      source: meeting.source,
      channel: meeting.channel,
      created_by: meeting.created_by,
      host_name: meeting.host_name,
      hosted_by_me: meeting.hosted_by_me,
      participants: meeting.participants.map((p) => ({
        id: p.id,
        name: p.name,
        avatar_color: p.avatar_color,
      })),
      overview_preview: meeting.summary.overview,
      topics: meeting.topics,
    };
  }, [meeting]);

  if (isDeleted) {
    return null;
  }

  if (isLoading) {
    return (
      <div className="flex flex-1 flex-col overflow-hidden">
        <div className="border-b border-border bg-card px-5 py-3">
          <Skeleton className="h-5 w-64" />
          <Skeleton className="mt-2 h-3.5 w-96" />
        </div>
        <div className="grid flex-1 gap-px bg-border lg:grid-cols-2">
          <div className="bg-card p-5 space-y-4">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-32 w-full" />
          </div>
          <div className="bg-card p-5 space-y-3">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        </div>
      </div>
    );
  }

  if (isError || !meeting) {
    return (
      <div className="m-6 flex flex-col items-center justify-center rounded-[10px] border border-border bg-card px-6 py-16 text-center">
        <AlertCircle className="mb-3 h-8 w-8 text-destructive" />
        <p className="text-sm font-semibold text-foreground">
          Could not load meeting
        </p>
        <p className="mt-1 text-xs text-muted-foreground">
          {error instanceof Error ? error.message : "Meeting not found."}
        </p>
        <div className="mt-4 flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            nativeButton={false}
            render={<Link href="/meetings" />}
          >
            <ArrowLeft className="mr-1.5 h-3.5 w-3.5" />
            Back to library
          </Button>
          <Button
            type="button"
            size="sm"
            onClick={() => refetch()}
            className="bg-primary text-primary-foreground hover:bg-primary/90"
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Retry
          </Button>
        </div>
      </div>
    );
  }

  const handleCopyLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      toast.success("Meeting link copied to clipboard.");
    } catch {
      toast.error("Could not copy link.");
    }
  };

  const handleDownload = async (format: "md" | "txt") => {
    try {
      await downloadMeetingExport(meeting.id, format);
      toast.success(`Downloaded ${format.toUpperCase()} export.`);
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Failed to download export.",
      );
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col lg:overflow-hidden">
      <header className="shrink-0 border-b border-border bg-card px-4 py-3 lg:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="ghost"
                size="icon-xs"
                nativeButton={false}
                render={<Link href="/meetings" />}
                aria-label="Back to meetings"
                className="text-muted-foreground hover:text-foreground"
              >
                <ArrowLeft className="h-4 w-4" />
              </Button>
              <SourceIcon source={meeting.source} />
              <h1 className="truncate text-lg font-semibold tracking-tight text-foreground">
                {meeting.title}
              </h1>
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                onClick={() => setEditOpen(true)}
                aria-label="Edit title and participants"
                className="text-muted-foreground hover:text-accent-foreground"
              >
                <Pencil className="h-3.5 w-3.5" />
              </Button>
              <Badge
                variant="secondary"
                className="bg-muted text-muted-foreground font-normal text-xs"
              >
                #{meeting.channel.name}
              </Badge>
            </div>

            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pl-7 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5" />
                {formatFullDateTime(meeting.started_at)}
              </span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" />
                {formatDuration(meeting.duration_seconds)}
              </span>
              <span>Host: {meeting.host_name ?? "Unknown"}</span>
              <span>Created by: {meeting.created_by}</span>
              <div className="flex items-center gap-1.5">
                <AvatarGroup className="-space-x-1 *:data-[slot=avatar]:ring-2 *:data-[slot=avatar]:ring-card">
                  {meeting.participants.slice(0, 5).map((p) => (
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
                <span>{meeting.participants.length} participants</span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setInfoOpen(true)}
              className="hidden border-border sm:inline-flex"
            >
              <Info className="mr-1.5 h-3.5 w-3.5" />
              Info
            </Button>

            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setShareOpen(true)}
              className="border-border"
            >
              <Share2 className="mr-1.5 h-3.5 w-3.5" />
              Share
            </Button>

            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="border-border"
                  />
                }
              >
                <Download className="mr-1.5 h-3.5 w-3.5" />
                Download
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => handleDownload("md")}>
                  Markdown (.md)
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => handleDownload("txt")}>
                  Plain text (.txt)
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-label="Meeting options"
                  />
                }
              >
                <MoreHorizontal className="h-4 w-4" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-48">
                <DropdownMenuItem onClick={() => setInfoOpen(true)}>
                  <Info className="h-4 w-4 text-muted-foreground" />
                  <span>Meeting info</span>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setEditOpen(true)}>
                  <Pencil className="h-4 w-4 text-muted-foreground" />
                  <span>Edit title & participants</span>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={handleCopyLink}>
                  <Copy className="h-4 w-4 text-muted-foreground" />
                  <span>Copy link</span>
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  variant="destructive"
                  onClick={() => setDeleteOpen(true)}
                >
                  <Trash2 className="h-4 w-4" />
                  <span>Delete meeting</span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-px bg-border lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(360px,43%)_1fr] lg:overflow-hidden">
        <div className="flex flex-col bg-card lg:min-h-0 lg:overflow-hidden">
          <SummaryPane
            meeting={meeting}
            activeChapterId={playback.activeChapterId}
            onSeekChapter={(ms) => playback.seek(ms, { enableFollow: true })}
          />
        </div>

        <div className="flex min-h-[520px] flex-col bg-card lg:min-h-0 lg:overflow-hidden">
          <TranscriptPane
            segments={meeting.segments}
            chapters={meeting.chapters}
            audioUrl={meeting.audio_url}
            playback={playback}
            audioRef={audioRef}
            initialFindQuery={qParam}
          />
        </div>
      </div>

      <DetailsDrawer
        meeting={drawerMeeting}
        open={infoOpen}
        onOpenChange={setInfoOpen}
      />

      <EditMeetingDialog
        meetingId={meeting.id}
        open={editOpen}
        onOpenChange={setEditOpen}
      />

      <DeleteMeetingDialog
        meetingId={meeting.id}
        meetingTitle={meeting.title}
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        onDeleted={() => {
          setIsDeleted(true);
          router.push("/meetings");
        }}
      />

      <ShareDialog
        meetingId={meeting.id}
        meetingTitle={meeting.title}
        open={shareOpen}
        onOpenChange={setShareOpen}
      />
    </div>
  );
}
