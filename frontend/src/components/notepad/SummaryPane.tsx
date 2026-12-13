"use client";

import { Check, Copy, FileText, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ActionItemList } from "@/components/notepad/ActionItemList";
import { ChapterList } from "@/components/notepad/ChapterList";
import { TopicList } from "@/components/notepad/TopicList";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { useRegenerateMeetingMutation } from "@/hooks/use-meetings";
import type { MeetingDetail } from "@/types/api";

export function SummaryPane({
  meeting,
  activeChapterId,
  onSeekChapter,
}: {
  meeting: MeetingDetail;
  activeChapterId: number | null;
  onSeekChapter: (startMs: number) => void;
}) {
  const regenerateMutation = useRegenerateMeetingMutation(meeting.id);
  const [copied, setCopied] = useState(false);

  const isExtractive = meeting.summary.source === "extractive";
  const canRegenerate = meeting.summary.source !== "curated";

  const handleCopySummary = async () => {
    const lines = [
      meeting.title,
      "",
      "Overview:",
      meeting.summary.overview,
      "",
    ];
    if (meeting.key_points.length > 0) {
      lines.push("Key Points:");
      for (const kp of meeting.key_points) {
        lines.push(`- ${kp.text}`);
      }
      lines.push("");
    }
    if (meeting.action_items.length > 0) {
      lines.push("Action Items:");
      for (const item of meeting.action_items) {
        const who = item.display_assignee ? ` (${item.display_assignee})` : "";
        lines.push(`- [${item.completed ? "x" : " "}] ${item.text}${who}`);
      }
    }

    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      setCopied(true);
      toast.success("Summary copied to clipboard.");
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error("Could not copy summary.");
    }
  };

  const handleRegenerate = async () => {
    try {
      await regenerateMutation.mutateAsync();
      toast.success("Meeting notes regenerated.");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Failed to regenerate notes.",
      );
    }
  };

  return (
    <div className="min-h-0 flex-1 space-y-5 overflow-y-auto bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-accent-foreground" />
          <span className="text-sm font-semibold text-foreground">
            AI Summary
          </span>
          {isExtractive && (
            <Badge className="bg-accent text-accent-foreground hover:bg-accent text-[11px] font-medium">
              Extractive summary
            </Badge>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {canRegenerate && (
            <Button
              type="button"
              variant="outline"
              size="xs"
              onClick={handleRegenerate}
              disabled={regenerateMutation.isPending}
              className="border-border text-foreground"
            >
              {regenerateMutation.isPending ? (
                <Loader2 className="mr-1 h-3 w-3 animate-spin" />
              ) : (
                <RefreshCw className="mr-1 h-3 w-3" />
              )}
              Regenerate notes
            </Button>
          )}

          <Button
            type="button"
            variant="outline"
            size="xs"
            onClick={handleCopySummary}
            className="border-border text-foreground"
          >
            {copied ? (
              <Check className="mr-1 h-3 w-3 text-emerald-500" />
            ) : (
              <Copy className="mr-1 h-3 w-3" />
            )}
            Copy summary
          </Button>
        </div>
      </div>

      <TopicList topics={meeting.topics} />

      <section className="space-y-1.5">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          Overview
        </h2>
        <p className="text-sm leading-relaxed text-foreground">
          {meeting.summary.overview}
        </p>
      </section>

      {meeting.key_points.length > 0 && (
        <section className="space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Key points
          </h2>
          <ul className="space-y-1.5">
            {meeting.key_points.map((kp) => (
              <li
                key={kp.id}
                className="flex items-start gap-2 text-sm leading-relaxed text-foreground"
              >
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
                <span>{kp.text}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {meeting.summary.notes && (
        <section className="space-y-1.5">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            <FileText className="h-3.5 w-3.5" />
            Notes
          </h2>
          <p className="whitespace-pre-line rounded-lg border border-border bg-muted/60 p-3 text-sm leading-relaxed text-foreground">
            {meeting.summary.notes}
          </p>
        </section>
      )}

      <Separator className="bg-border" />

      <ActionItemList
        meetingId={meeting.id}
        items={meeting.action_items}
        participants={meeting.participants}
      />

      {meeting.chapters.length > 0 && (
        <>
          <Separator className="bg-border" />
          <ChapterList
            chapters={meeting.chapters}
            activeChapterId={activeChapterId}
            onSeek={onSeekChapter}
          />
        </>
      )}
    </div>
  );
}
