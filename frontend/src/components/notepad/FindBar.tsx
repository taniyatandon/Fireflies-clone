"use client";

import { ChevronDown, ChevronUp, LocateFixed, Search, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function FindBar({
  query,
  onQueryChange,
  matchCount,
  activeMatchIndex,
  onPrev,
  onNext,
  showSync,
  onSync,
}: {
  query: string;
  onQueryChange: (value: string) => void;
  matchCount: number;
  activeMatchIndex: number;
  onPrev: () => void;
  onNext: () => void;
  showSync: boolean;
  onSync: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/40 px-4 py-2">
      <div className="flex min-w-[200px] flex-1 items-center gap-1.5">
        <div className="relative max-w-xs flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder="Find in transcript..."
            className="h-7 border-border bg-card pl-8 pr-7 text-xs"
          />
          {query && (
            <button
              type="button"
              onClick={() => onQueryChange("")}
              aria-label="Clear find"
              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>

        {query.trim() && (
          <div className="flex items-center gap-1 text-xs text-muted-foreground">
            <span className="min-w-[46px] text-center tabular-nums">
              {matchCount === 0
                ? "0 / 0"
                : `${activeMatchIndex + 1} / ${matchCount}`}
            </span>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              onClick={onPrev}
              disabled={matchCount === 0}
              aria-label="Previous match"
            >
              <ChevronUp className="h-3.5 w-3.5" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              onClick={onNext}
              disabled={matchCount === 0}
              aria-label="Next match"
            >
              <ChevronDown className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>

      {showSync && (
        <Button
          type="button"
          size="xs"
          onClick={onSync}
          className="bg-primary text-primary-foreground hover:bg-primary/90"
        >
          <LocateFixed className="mr-1 h-3 w-3" />
          Sync
        </Button>
      )}
    </div>
  );
}
