"use client";

import { ListOrdered } from "lucide-react";

import { formatMs } from "@/lib/time";
import type { Chapter } from "@/types/api";
import { cn } from "cn";

export function ChapterList({
  chapters,
  activeChapterId,
  onSeek,
}: {
  chapters: Chapter[];
  activeChapterId: number | null;
  onSeek: (startMs: number) => void;
}) {
  if (chapters.length === 0) return null;

  return (
    <section className="space-y-2.5">
      <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        <ListOrdered className="h-3.5 w-3.5" />
        Chapters
      </h2>
      <div className="space-y-1.5">
        {chapters.map((chapter) => {
          const isActive = activeChapterId === chapter.id;
          return (
            <button
              key={chapter.id}
              type="button"
              onClick={() => onSeek(chapter.start_ms)}
              className={cn(
                "group flex w-full items-start gap-2.5 rounded-lg border px-3 py-2 text-left transition-colors",
                isActive
                  ? "border-ring/40 bg-accent/70"
                  : "border-border bg-muted/40 hover:border-ring/40 hover:bg-accent/40",
              )}
            >
              <span
                className={cn(
                  "mt-0.5 shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] font-medium tabular-nums ring-1",
                  isActive
                    ? "bg-primary text-primary-foreground ring-primary"
                    : "bg-card text-accent-foreground ring-border group-hover:ring-ring/40",
                )}
              >
                {formatMs(chapter.start_ms)}
              </span>
              <div className="min-w-0 flex-1">
                <p
                  className={cn(
                    "text-sm font-medium",
                    isActive
                      ? "text-accent-foreground"
                      : "text-foreground group-hover:text-accent-foreground",
                  )}
                >
                  {chapter.title}
                </p>
                {chapter.body && (
                  <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                    {chapter.body}
                  </p>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
