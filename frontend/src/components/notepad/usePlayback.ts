"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { Chapter, TranscriptSegment } from "@/types/api";

export function findActiveSegmentId(
  segments: TranscriptSegment[],
  currentMs: number,
): number | null {
  if (segments.length === 0) return null;
  if (currentMs < segments[0].start_ms) return null;

  let lo = 0;
  let hi = segments.length - 1;
  let candidate: TranscriptSegment | null = null;

  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (segments[mid].start_ms <= currentMs) {
      candidate = segments[mid];
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }

  if (candidate !== null && currentMs < candidate.end_ms) {
    return candidate.id;
  }
  return null;
}

export function findActiveChapterId(
  chapters: Chapter[],
  currentMs: number,
  durationMs: number,
): number | null {
  if (chapters.length === 0) return null;
  if (currentMs < chapters[0].start_ms || currentMs >= durationMs) return null;

  let active: Chapter | null = null;
  for (const ch of chapters) {
    if (ch.start_ms <= currentMs) {
      active = ch;
    } else {
      break;
    }
  }
  return active?.id ?? null;
}

export interface PlaybackControls {
  durationMs: number;
  playing: boolean;
  rate: number;
  follow: boolean;
  activeSegmentId: number | null;
  activeChapterId: number | null;
  hasAudio: boolean;
  getCurrentMs: () => number;
  subscribeTime: (listener: (ms: number) => void) => () => void;
  toggle: () => void;
  seek: (ms: number, options?: { enableFollow?: boolean }) => void;
  skip: (deltaMs: number) => void;
  stepSegment: (direction: -1 | 1) => void;
  setRate: (rate: number) => void;
  setFollow: (follow: boolean) => void;
}

export function usePlayback({
  segments,
  chapters = [],
  durationSeconds,
  audioUrl,
  initialSeekMs,
}: {
  segments: TranscriptSegment[];
  chapters?: Chapter[];
  durationSeconds: number;
  audioUrl: string | null;
  initialSeekMs?: number | null;
}): {
  playback: PlaybackControls;
  audioRef: React.RefObject<HTMLAudioElement | null>;
} {
  const durationMs = useMemo(() => {
    if (segments.length > 0) {
      return segments[segments.length - 1].end_ms;
    }
    return Math.max(0, durationSeconds * 1000);
  }, [segments, durationSeconds]);

  const initialClamped = useMemo(() => {
    if (
      initialSeekMs === null ||
      initialSeekMs === undefined ||
      !Number.isFinite(initialSeekMs)
    ) {
      return 0;
    }
    return Math.min(durationMs, Math.max(0, initialSeekMs));
  }, [initialSeekMs, durationMs]);

  const [playing, setPlaying] = useState(false);
  const [rate, setRateState] = useState(1);
  const [follow, setFollow] = useState(true);
  const [activeSegmentId, setActiveSegmentId] = useState<number | null>(() =>
    findActiveSegmentId(segments, initialClamped),
  );
  const [activeChapterId, setActiveChapterId] = useState<number | null>(() =>
    findActiveChapterId(chapters, initialClamped, durationMs),
  );

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const currentMsRef = useRef<number>(initialClamped);
  const rateRef = useRef<number>(1);
  const activeIdRef = useRef<number | null>(activeSegmentId);
  const activeChapterRef = useRef<number | null>(activeChapterId);
  const listenersRef = useRef<Set<(ms: number) => void>>(new Set());

  const emitTime = useCallback(
    (ms: number) => {
      currentMsRef.current = ms;
      for (const listener of listenersRef.current) {
        listener(ms);
      }
      const nextActive = findActiveSegmentId(segments, ms);
      if (nextActive !== activeIdRef.current) {
        activeIdRef.current = nextActive;
        setActiveSegmentId(nextActive);
      }
      const nextChapter = findActiveChapterId(chapters, ms, durationMs);
      if (nextChapter !== activeChapterRef.current) {
        activeChapterRef.current = nextChapter;
        setActiveChapterId(nextChapter);
      }
    },
    [segments, chapters, durationMs],
  );

  useEffect(() => {
    emitTime(initialClamped);
  }, [initialClamped, emitTime]);

  useEffect(() => {
    rateRef.current = rate;
    if (audioRef.current) {
      audioRef.current.playbackRate = rate;
    }
  }, [rate]);

  const seek = useCallback(
    (ms: number, options?: { enableFollow?: boolean }) => {
      const clamped = Math.min(durationMs, Math.max(0, ms));
      if (audioUrl && audioRef.current) {
        audioRef.current.currentTime = clamped / 1000;
      }
      emitTime(clamped);
      if (options?.enableFollow) {
        setFollow(true);
      }
    },
    [durationMs, audioUrl, emitTime],
  );

  const toggle = useCallback(() => {
    if (!audioUrl || !audioRef.current || durationMs <= 0) return;

    const el = audioRef.current;
    if (el.paused) {
      if (currentMsRef.current >= durationMs) {
        el.currentTime = 0;
      }
      el.playbackRate = rateRef.current;
      void el.play();
      setPlaying(true);
    } else {
      el.pause();
      setPlaying(false);
    }
  }, [durationMs, audioUrl]);

  const skip = useCallback(
    (deltaMs: number) => {
      seek(currentMsRef.current + deltaMs, { enableFollow: true });
    },
    [seek],
  );

  const stepSegment = useCallback(
    (direction: -1 | 1) => {
      if (segments.length === 0) return;
      const curId = activeIdRef.current;
      if (curId === null) {
        const target =
          direction === 1
            ? segments.find((s) => s.start_ms > currentMsRef.current) ?? segments[0]
            : [...segments].reverse().find((s) => s.start_ms < currentMsRef.current) ??
              segments[segments.length - 1];
        seek(target.start_ms, { enableFollow: true });
        return;
      }
      const idx = segments.findIndex((s) => s.id === curId);
      if (idx === -1) return;
      const nextIdx = Math.min(segments.length - 1, Math.max(0, idx + direction));
      seek(segments[nextIdx].start_ms, { enableFollow: true });
    },
    [segments, seek],
  );

  const setRate = useCallback((nextRate: number) => {
    rateRef.current = nextRate;
    setRateState(nextRate);
  }, []);

  useEffect(() => {
    if (!playing || !audioUrl) return;

    let rafId = 0;
    const tick = () => {
      if (audioRef.current) {
        const el = audioRef.current;
        const nextMs = Math.min(
          durationMs,
          Math.max(0, Math.round(el.currentTime * 1000)),
        );
        emitTime(nextMs);
        if (el.ended || nextMs >= durationMs) {
          setPlaying(false);
          return;
        }
      }
      rafId = requestAnimationFrame(tick);
    };

    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [playing, audioUrl, durationMs, emitTime]);

  // Keyboard navigation outside form fields: Left/Right seek, Space toggles real audio when present.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target) {
        const tag = target.tagName.toLowerCase();
        if (
          tag === "input" ||
          tag === "textarea" ||
          tag === "select" ||
          target.isContentEditable
        ) {
          return;
        }
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;

      if (event.code === "Space" && audioUrl) {
        event.preventDefault();
        toggle();
      } else if (event.code === "ArrowLeft") {
        event.preventDefault();
        skip(-5000);
      } else if (event.code === "ArrowRight") {
        event.preventDefault();
        skip(5000);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [audioUrl, toggle, skip]);

  const getCurrentMs = useCallback(() => currentMsRef.current, []);

  const subscribeTime = useCallback((listener: (ms: number) => void) => {
    listenersRef.current.add(listener);
    listener(currentMsRef.current);
    return () => {
      listenersRef.current.delete(listener);
    };
  }, []);

  return {
    playback: {
      durationMs,
      playing,
      rate,
      follow,
      activeSegmentId,
      activeChapterId,
      hasAudio: Boolean(audioUrl),
      getCurrentMs,
      subscribeTime,
      toggle,
      seek,
      skip,
      stepSegment,
      setRate,
      setFollow,
    },
    audioRef,
  };
}
