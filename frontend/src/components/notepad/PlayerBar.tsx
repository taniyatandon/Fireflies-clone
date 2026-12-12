"use client";

import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  RotateCcw,
  RotateCw,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useEffect, useState } from "react";

import type { PlaybackControls } from "@/components/notepad/usePlayback";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { formatMs } from "@/lib/time";
import type { Chapter } from "@/types/api";

const SPEEDS = ["0.75", "1", "1.25", "1.5", "2"];

export function PlayerBar({
  playback,
  audioRef,
  chapters,
  audioUrl,
}: {
  playback: PlaybackControls;
  audioRef: React.RefObject<HTMLAudioElement | null>;
  chapters: Chapter[];
  audioUrl: string | null;
}) {
  const [displayMs, setDisplayMs] = useState<number>(0);

  useEffect(() => {
    return playback.subscribeTime((ms) => {
      setDisplayMs(ms);
    });
  }, [playback]);

  const progressPct =
    playback.durationMs > 0
      ? Math.min(100, Math.max(0, (displayMs / playback.durationMs) * 100))
      : 0;

  return (
    <div className="shrink-0 border-b border-border bg-muted/50 px-4 py-3">
      {audioUrl && (
        <audio ref={audioRef} src={audioUrl} preload="metadata" />
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        {playback.hasAudio ? (
          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              onClick={() => playback.skip(-15_000)}
              title="Back 15 seconds"
              aria-label="Back 15 seconds"
              className="text-muted-foreground hover:text-foreground"
            >
              <RotateCcw className="h-4 w-4" />
            </Button>

            <Button
              type="button"
              size="icon"
              onClick={playback.toggle}
              aria-label={playback.playing ? "Pause" : "Play"}
              className="h-8 w-8 rounded-full bg-primary text-primary-foreground shadow-xs hover:bg-primary/90"
            >
              {playback.playing ? (
                <Pause className="h-4 w-4" />
              ) : (
                <Play className="ml-0.5 h-4 w-4" />
              )}
            </Button>

            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              onClick={() => playback.skip(15_000)}
              title="Forward 15 seconds"
              aria-label="Forward 15 seconds"
              className="text-muted-foreground hover:text-foreground"
            >
              <RotateCw className="h-4 w-4" />
            </Button>

            <div className="ml-1.5 font-mono text-xs text-foreground tabular-nums">
              <span>{formatMs(displayMs)}</span>
              <span className="mx-1 text-muted-foreground">/</span>
              <span className="text-muted-foreground">
                {formatMs(playback.durationMs)}
              </span>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="icon"
              disabled
              title="Audio recording unavailable for this meeting"
              aria-label="Audio playback unavailable"
              className="h-8 w-8 rounded-full bg-muted text-muted-foreground opacity-80"
            >
              <Play className="ml-0.5 h-3.5 w-3.5" />
            </Button>
            <div className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground">
              <VolumeX className="h-3.5 w-3.5 text-muted-foreground" />
              <span className="font-medium text-foreground">
                Audio unavailable
              </span>
              <span className="hidden sm:inline">
                · Use timeline or click lines to jump
              </span>
            </div>
          </div>
        )}

        <div className="flex items-center gap-1.5">
          {!playback.hasAudio && (
            <div className="mr-1 flex items-center gap-1">
              <Button
                type="button"
                size="icon-xs"
                variant="outline"
                onClick={() => playback.stepSegment(-1)}
                title="Previous segment"
                aria-label="Previous segment"
                className="border-border bg-card text-muted-foreground hover:text-foreground"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                size="icon-xs"
                variant="outline"
                onClick={() => playback.stepSegment(1)}
                title="Next segment"
                aria-label="Next segment"
                className="border-border bg-card text-muted-foreground hover:text-foreground"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
              <div className="ml-1 font-mono text-xs text-foreground tabular-nums">
                <span>{formatMs(displayMs)}</span>
                <span className="mx-1 text-muted-foreground">/</span>
                <span className="text-muted-foreground">
                  {formatMs(playback.durationMs)}
                </span>
              </div>
            </div>
          )}

          {playback.hasAudio && (
            <>
              <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                <Volume2 className="h-3.5 w-3.5 text-accent-foreground" />
                Audio
              </span>
              <Select
                value={String(playback.rate)}
                onValueChange={(val) => playback.setRate(Number(val ?? "1"))}
              >
                <SelectTrigger className="h-7 w-[68px] border-border bg-card px-2 text-xs">
                  <SelectValue>{`${playback.rate}x`}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {SPEEDS.map((s) => (
                    <SelectItem key={s} value={s}>
                      {s}x
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </>
          )}
        </div>
      </div>

      <div className="relative mt-2.5 flex h-4 items-center">
        <div className="relative h-1.5 w-full rounded-full bg-border">
          <div
            className={
              playback.hasAudio
                ? "h-full rounded-full bg-primary"
                : "h-full rounded-full bg-primary/65"
            }
            style={{ width: `${progressPct}%` }}
          />

          {playback.durationMs > 0 &&
            chapters.map((chapter) => {
              const leftPct = Math.min(
                100,
                Math.max(0, (chapter.start_ms / playback.durationMs) * 100),
              );
              return (
                <span
                  key={chapter.id}
                  title={`${formatMs(chapter.start_ms)} · ${chapter.title}`}
                  style={{ left: `${leftPct}%` }}
                  className="pointer-events-none absolute top-1/2 h-2.5 w-0.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-foreground/40"
                />
              );
            })}
        </div>

        <input
          type="range"
          min={0}
          max={Math.max(1, playback.durationMs)}
          value={displayMs}
          onChange={(e) =>
            playback.seek(Number(e.target.value), { enableFollow: true })
          }
          aria-label="Transcript timestamp timeline"
          className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
        />
      </div>
    </div>
  );
}
