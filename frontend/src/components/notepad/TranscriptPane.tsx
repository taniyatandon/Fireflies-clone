"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { FindBar } from "@/components/notepad/FindBar";
import { PlayerBar } from "@/components/notepad/PlayerBar";
import { TranscriptLine } from "@/components/notepad/TranscriptLine";
import type { PlaybackControls } from "@/components/notepad/usePlayback";
import type { Chapter, TranscriptSegment } from "@/types/api";
import { cn } from "cn";

export function TranscriptPane({
  segments,
  chapters,
  audioUrl,
  playback,
  audioRef,
  initialFindQuery = "",
}: {
  segments: TranscriptSegment[];
  chapters: Chapter[];
  audioUrl: string | null;
  playback: PlaybackControls;
  audioRef: React.RefObject<HTMLAudioElement | null>;
  initialFindQuery?: string;
}) {
  const [findQuery, setFindQuery] = useState(initialFindQuery);
  const [lastInitialFind, setLastInitialFind] = useState(initialFindQuery);
  const [activeMatchIdx, setActiveMatchIdx] = useState(0);
  const [speakerFilter, setSpeakerFilter] = useState<string | null>(null);

  if (initialFindQuery !== lastInitialFind) {
    setLastInitialFind(initialFindQuery);
    setFindQuery(initialFindQuery);
    setActiveMatchIdx(0);
  }

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const lineRefs = useRef<Map<number, HTMLButtonElement>>(new Map());
  const programmaticScrollRef = useRef(false);
  const clearFlagTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const registerLineRef = useCallback(
    (id: number, el: HTMLButtonElement | null) => {
      if (el) {
        lineRefs.current.set(id, el);
      } else {
        lineRefs.current.delete(id);
      }
    },
    [],
  );

  const speakers = useMemo(() => {
    const seen = new Map<string, { label: string; color: string }>();
    for (const seg of segments) {
      const key = seg.display_speaker.toLowerCase();
      if (!seen.has(key)) {
        seen.set(key, {
          label: seg.display_speaker,
          color: seg.avatar_color,
        });
      }
    }
    return Array.from(seen.values());
  }, [segments]);

  const visibleSegments = useMemo(() => {
    if (!speakerFilter) return segments;
    const target = speakerFilter.toLowerCase();
    return segments.filter(
      (seg) => seg.display_speaker.toLowerCase() === target,
    );
  }, [segments, speakerFilter]);

  const matchingSegmentIds = useMemo(() => {
    const q = findQuery.trim().toLowerCase();
    if (!q) return [];
    return visibleSegments
      .filter((seg) => seg.text.toLowerCase().includes(q))
      .map((seg) => seg.id);
  }, [visibleSegments, findQuery]);

  const handleQueryChange = (nextQuery: string) => {
    setFindQuery(nextQuery);
    setActiveMatchIdx(0);
  };

  const handleSpeakerChange = (nextSpeaker: string | null) => {
    setSpeakerFilter(nextSpeaker);
    setActiveMatchIdx(0);
  };

  const matchingSet = useMemo(
    () => new Set(matchingSegmentIds),
    [matchingSegmentIds],
  );

  const scrollToSegment = useCallback((segmentId: number | null) => {
    if (!segmentId) return;
    const el = lineRefs.current.get(segmentId);
    if (!el) return;

    programmaticScrollRef.current = true;
    if (clearFlagTimerRef.current) {
      clearTimeout(clearFlagTimerRef.current);
    }
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    clearFlagTimerRef.current = setTimeout(() => {
      programmaticScrollRef.current = false;
    }, 450);
  }, []);

  useEffect(() => {
    if (playback.follow && playback.activeSegmentId !== null) {
      scrollToSegment(playback.activeSegmentId);
    }
  }, [playback.follow, playback.activeSegmentId, scrollToSegment]);

  const handleUserManualScroll = () => {
    if (programmaticScrollRef.current) return;
    if (playback.follow) {
      playback.setFollow(false);
    }
  };

  const handleSync = () => {
    playback.setFollow(true);
    scrollToSegment(playback.activeSegmentId);
  };

  const jumpToMatch = (nextIndex: number) => {
    if (matchingSegmentIds.length === 0) return;
    const wrapped =
      (nextIndex + matchingSegmentIds.length) % matchingSegmentIds.length;
    setActiveMatchIdx(wrapped);
    const segId = matchingSegmentIds[wrapped];
    const seg = visibleSegments.find((s) => s.id === segId);
    if (seg) {
      playback.seek(seg.start_ms, { enableFollow: true });
      scrollToSegment(seg.id);
    }
  };

  const activeMatchSegmentId =
    matchingSegmentIds.length > 0
      ? matchingSegmentIds[activeMatchIdx % matchingSegmentIds.length]
      : null;

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-card">
      <PlayerBar
        playback={playback}
        audioRef={audioRef}
        chapters={chapters}
        audioUrl={audioUrl}
      />

      <FindBar
        query={findQuery}
        onQueryChange={handleQueryChange}
        matchCount={matchingSegmentIds.length}
        activeMatchIndex={
          matchingSegmentIds.length > 0
            ? activeMatchIdx % matchingSegmentIds.length
            : 0
        }
        onPrev={() => jumpToMatch(activeMatchIdx - 1)}
        onNext={() => jumpToMatch(activeMatchIdx + 1)}
        showSync={!playback.follow}
        onSync={handleSync}
      />

      {speakers.length > 1 && (
        <div className="flex items-center gap-1.5 overflow-x-auto border-b border-border px-4 py-2">
          <button
            type="button"
            onClick={() => handleSpeakerChange(null)}
            className={cn(
              "shrink-0 rounded-full px-2.5 py-1 text-xs font-medium transition-colors",
              speakerFilter === null
                ? "bg-primary text-primary-foreground"
                : "bg-muted text-muted-foreground hover:text-foreground",
            )}
          >
            All speakers
          </button>
          {speakers.map((s) => {
            const active =
              speakerFilter?.toLowerCase() === s.label.toLowerCase();
            return (
              <button
                key={s.label}
                type="button"
                onClick={() => handleSpeakerChange(active ? null : s.label)}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
                  active
                    ? "border-ring bg-accent text-accent-foreground"
                    : "border-border bg-card text-muted-foreground hover:text-foreground",
                )}
              >
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: s.color }}
                />
                {s.label}
              </button>
            );
          })}
        </div>
      )}

      <div
        ref={scrollContainerRef}
        onWheel={handleUserManualScroll}
        onTouchMove={handleUserManualScroll}
        onScroll={handleUserManualScroll}
        className="min-h-0 flex-1 space-y-1 overflow-y-auto p-3"
      >
        {visibleSegments.length === 0 ? (
          <div className="py-12 text-center text-sm text-muted-foreground">
            No transcript lines match the selected speaker filter.
          </div>
        ) : (
          visibleSegments.map((seg) => (
            <TranscriptLine
              key={seg.id}
              segment={seg}
              isActive={playback.activeSegmentId === seg.id}
              isSearchMatch={
                matchingSet.has(seg.id) || activeMatchSegmentId === seg.id
              }
              findQuery={findQuery}
              onSeek={(ms) => playback.seek(ms, { enableFollow: true })}
              registerRef={registerLineRef}
            />
          ))
        )}
      </div>
    </div>
  );
}
