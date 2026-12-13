"use client";

import { Clock, FileText, Loader2, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useGlobalSearchQuery } from "@/hooks/use-meta";
import { formatDuration, formatMs, getDateGroupLabel } from "@/lib/time";
import type { SearchHit } from "@/types/api";

export function CommandSearch({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query), 180);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        onOpenChange(!open);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onOpenChange]);

  const { data: hits = [], isFetching } = useGlobalSearchQuery(debouncedQuery);

  const handleSelect = (hit: SearchHit) => {
    onOpenChange(false);
    setQuery("");
    if (hit.snippet) {
      const params = new URLSearchParams({
        t: String(hit.snippet.start_ms),
        q: debouncedQuery.trim(),
      });
      router.push(`/meetings/${hit.id}?${params.toString()}`);
    } else {
      router.push(`/meetings/${hit.id}`);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl p-0 gap-0 overflow-hidden">
        <DialogHeader className="sr-only">
          <DialogTitle>Search meetings and transcripts</DialogTitle>
        </DialogHeader>
        <div className="flex items-center border-b border-border px-3 py-2.5">
          <Search className="mr-2.5 h-4 w-4 shrink-0 text-muted-foreground" />
          <Input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search meeting titles, participants, or transcript phrases..."
            className="h-8 border-0 bg-transparent px-0 text-sm shadow-none focus-visible:ring-0"
          />
          {isFetching && (
            <Loader2 className="ml-2 h-4 w-4 shrink-0 animate-spin text-accent-foreground" />
          )}
        </div>

        <div className="max-h-96 overflow-y-auto p-2">
          {!debouncedQuery.trim() ? (
            <div className="px-3 py-8 text-center text-xs text-muted-foreground">
              Type a keyword like{" "}
              <span className="font-medium text-foreground">beta</span>,{" "}
              <span className="font-medium text-foreground">SOC2</span>, or a
              participant name.
            </div>
          ) : hits.length === 0 && !isFetching ? (
            <div className="px-3 py-8 text-center text-xs text-muted-foreground">
              No matching meetings or transcript lines for &ldquo;{debouncedQuery}&rdquo;.
            </div>
          ) : (
            <div className="space-y-1">
              {hits.map((hit) => (
                <button
                  key={hit.id}
                  type="button"
                  onClick={() => handleSelect(hit)}
                  className="flex w-full flex-col gap-1 rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-accent/70"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <FileText className="h-4 w-4 shrink-0 text-accent-foreground" />
                      <span className="truncate text-sm font-medium text-foreground">
                        {hit.title}
                      </span>
                    </div>
                    <div className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
                      <Badge
                        variant="secondary"
                        className="bg-muted text-muted-foreground font-normal text-[11px]"
                      >
                        {hit.channel.name}
                      </Badge>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-3 w-3" />
                        {formatDuration(hit.duration_seconds)}
                      </span>
                    </div>
                  </div>
                  {hit.snippet ? (
                    <div className="ml-6 rounded-md border border-border bg-muted/70 px-2.5 py-1.5 text-xs text-foreground">
                      <span className="mr-2 font-mono text-[11px] text-accent-foreground">
                        {formatMs(hit.snippet.start_ms)}
                      </span>
                      <span className="mr-1 font-medium">
                        {hit.snippet.speaker_label}:
                      </span>
                      <span className="line-clamp-2 text-muted-foreground">
                        {hit.snippet.text}
                      </span>
                    </div>
                  ) : (
                    <p className="ml-6 truncate text-xs text-muted-foreground">
                      {getDateGroupLabel(hit.started_at)} · Host: {hit.host_name ?? "Unknown"}
                    </p>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
