"use client";

import { memo, type ReactNode } from "react";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { formatMs, getInitials } from "@/lib/time";
import type { TranscriptSegment } from "@/types/api";
import { cn } from "cn";

function highlightMatches(text: string, query: string): ReactNode {
  const trimmed = query.trim();
  if (!trimmed) return text;

  const escaped = trimmed.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const regex = new RegExp(`(${escaped})`, "gi");
  const parts = text.split(regex);

  return parts.map((part, idx) =>
    idx % 2 === 1 ? (
      <mark
        key={idx}
        className="rounded-xs bg-amber-200/80 px-0.5 text-[#1B1C1F] dark:bg-amber-400/30 dark:text-amber-100"
      >
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

export const TranscriptLine = memo(function TranscriptLine({
  segment,
  isActive,
  isSearchMatch,
  findQuery,
  onSeek,
  registerRef,
}: {
  segment: TranscriptSegment;
  isActive: boolean;
  isSearchMatch: boolean;
  findQuery: string;
  onSeek: (startMs: number) => void;
  registerRef: (id: number, el: HTMLButtonElement | null) => void;
}) {
  return (
    <button
      ref={(el) => registerRef(segment.id, el)}
      type="button"
      onClick={() => onSeek(segment.start_ms)}
      className={cn(
        "group relative flex w-full items-start gap-3 rounded-lg px-3 py-2.5 text-left transition-colors",
        isActive
          ? "bg-accent ring-1 ring-ring/30"
          : isSearchMatch
            ? "bg-amber-50/80 hover:bg-amber-100/70 dark:bg-amber-950/35 dark:hover:bg-amber-950/55"
            : "hover:bg-muted/70",
      )}
    >
      {isActive && (
        <span
          aria-hidden="true"
          className="absolute top-2 bottom-2 left-0 w-1 rounded-r-full bg-primary"
        />
      )}

      <Avatar size="sm" className="mt-0.5 shrink-0">
        <AvatarFallback
          style={{ backgroundColor: segment.avatar_color }}
          className="text-[10px] font-medium text-white"
        >
          {getInitials(segment.display_speaker)}
        </AvatarFallback>
      </Avatar>

      <div className="min-w-0 flex-1 space-y-0.5">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              "text-xs font-semibold",
              isActive ? "text-accent-foreground" : "text-foreground",
            )}
          >
            {segment.display_speaker}
          </span>
          <span className="font-mono text-[11px] text-muted-foreground tabular-nums group-hover:text-accent-foreground">
            {formatMs(segment.start_ms)}
          </span>
        </div>
        <p className="text-sm leading-relaxed text-foreground">
          {highlightMatches(segment.text, findQuery)}
        </p>
      </div>
    </button>
  );
});
