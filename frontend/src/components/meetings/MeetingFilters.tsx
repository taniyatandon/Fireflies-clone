"use client";

import { ArrowUpDown, Search, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { Channel, MeetingsQueryParams } from "@/types/api";

export function MeetingFilters({
  searchValue,
  onSearchChange,
  params,
  onUpdateParam,
  onClearAll,
  participantOptions,
  topicOptions,
  channels,
}: {
  searchValue: string;
  onSearchChange: (value: string) => void;
  params: MeetingsQueryParams;
  onUpdateParam: (key: keyof MeetingsQueryParams, value: string | undefined) => void;
  onClearAll: () => void;
  participantOptions: string[];
  topicOptions: string[];
  channels: Channel[];
}) {
  const hasActiveFilters = Boolean(
    searchValue.trim() ||
      params.date ||
      params.participant ||
      params.duration ||
      params.source ||
      params.channel ||
      params.hosted ||
      params.topic ||
      (params.sort && params.sort !== "newest"),
  );

  const dateLabels: Record<string, string> = {
    any: "Any date",
    today: "Today",
    "7d": "Last 7 days",
    "14d": "Last 14 days",
    "30d": "Last 30 days",
  };
  const durationLabels: Record<string, string> = {
    all: "Any length",
    lt15: "Under 15m",
    "15-30": "15 – 30m",
    "30-60": "30 – 60m",
    "60-90": "60 – 90m",
    gt90: "90m+",
  };
  const sourceLabels: Record<string, string> = {
    all: "All sources",
    notetaker: "Notetaker",
    upload: "Upload",
    desktop: "Desktop",
    extension: "Extension",
  };
  const sortLabels: Record<string, string> = {
    newest: "Newest first",
    oldest: "Oldest first",
  };
  const selectedChannelName = params.channel
    ? (channels.find((c) => c.slug === params.channel)?.name ?? params.channel)
    : "All channels";

  return (
    <div className="space-y-2.5 rounded-[10px] border border-border bg-card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[180px] flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={searchValue}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Filter meetings..."
            className="h-8 border-border bg-background/50 pl-8 pr-8 text-xs"
          />
          {searchValue && (
            <button
              type="button"
              onClick={() => onSearchChange("")}
              aria-label="Clear search"
              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        <Select
          value={params.date ?? "any"}
          onValueChange={(v) =>
            onUpdateParam("date", !v || v === "any" ? undefined : v)
          }
        >
          <SelectTrigger className="h-8 w-[124px] border-border bg-card text-xs">
            <SelectValue>{dateLabels[params.date ?? "any"] ?? "Any date"}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="any">Any date</SelectItem>
            <SelectItem value="today">Today</SelectItem>
            <SelectItem value="7d">Last 7 days</SelectItem>
            <SelectItem value="14d">Last 14 days</SelectItem>
            <SelectItem value="30d">Last 30 days</SelectItem>
          </SelectContent>
        </Select>

        <Select
          value={params.participant ?? "all"}
          onValueChange={(v) =>
            onUpdateParam("participant", !v || v === "all" ? undefined : v)
          }
        >
          <SelectTrigger className="h-8 w-[148px] border-border bg-card text-xs">
            <SelectValue>{params.participant ?? "All participants"}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All participants</SelectItem>
            {participantOptions.map((name) => (
              <SelectItem key={name} value={name}>
                {name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={params.channel ?? "all"}
          onValueChange={(v) =>
            onUpdateParam("channel", !v || v === "all" ? undefined : v)
          }
        >
          <SelectTrigger className="h-8 w-[130px] border-border bg-card text-xs">
            <SelectValue>{selectedChannelName}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All channels</SelectItem>
            {channels.map((ch) => (
              <SelectItem key={ch.slug} value={ch.slug}>
                {ch.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={params.topic ?? "all"}
          onValueChange={(v) =>
            onUpdateParam("topic", !v || v === "all" ? undefined : v)
          }
        >
          <SelectTrigger className="h-8 w-[128px] border-border bg-card text-xs">
            <SelectValue>{params.topic ?? "All topics"}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All topics</SelectItem>
            {topicOptions.map((t) => (
              <SelectItem key={t} value={t}>
                {t}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={params.duration ?? "all"}
          onValueChange={(v) =>
            onUpdateParam("duration", !v || v === "all" ? undefined : v)
          }
        >
          <SelectTrigger className="h-8 w-[124px] border-border bg-card text-xs">
            <SelectValue>
              {durationLabels[params.duration ?? "all"] ?? "Any length"}
            </SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Any length</SelectItem>
            <SelectItem value="lt15">Under 15m</SelectItem>
            <SelectItem value="15-30">15 – 30m</SelectItem>
            <SelectItem value="30-60">30 – 60m</SelectItem>
            <SelectItem value="60-90">60 – 90m</SelectItem>
            <SelectItem value="gt90">90m+</SelectItem>
          </SelectContent>
        </Select>

        <Select
          value={params.source ?? "all"}
          onValueChange={(v) =>
            onUpdateParam("source", !v || v === "all" ? undefined : v)
          }
        >
          <SelectTrigger className="h-8 w-[122px] border-border bg-card text-xs">
            <SelectValue>
              {sourceLabels[params.source ?? "all"] ?? "All sources"}
            </SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All sources</SelectItem>
            <SelectItem value="notetaker">Notetaker</SelectItem>
            <SelectItem value="upload">Upload</SelectItem>
            <SelectItem value="desktop">Desktop</SelectItem>
            <SelectItem value="extension">Extension</SelectItem>
          </SelectContent>
        </Select>

        <Select
          value={params.sort ?? "newest"}
          onValueChange={(v) =>
            onUpdateParam("sort", !v || v === "newest" ? undefined : v)
          }
        >
          <SelectTrigger className="h-8 w-auto min-w-[138px] border-border bg-card text-xs">
            <ArrowUpDown className="mr-1 h-3 w-3 shrink-0 text-muted-foreground" />
            <SelectValue>
              {sortLabels[params.sort ?? "newest"] ?? "Newest first"}
            </SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="newest">Newest first</SelectItem>
            <SelectItem value="oldest">Oldest first</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {(params.topic || params.hosted || hasActiveFilters) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {params.hosted && (
              <Badge className="gap-1 bg-accent font-normal text-xs text-accent-foreground hover:bg-accent">
                {params.hosted === "me" ? "Hosted by me" : "Shared with me"}
                <button
                  type="button"
                  onClick={() => onUpdateParam("hosted", undefined)}
                  aria-label="Remove host filter"
                >
                  <X className="h-3 w-3" />
                </button>
              </Badge>
            )}
            {params.topic && (
              <Badge className="gap-1 bg-accent font-normal text-xs text-accent-foreground hover:bg-accent">
                Topic: {params.topic}
                <button
                  type="button"
                  onClick={() => onUpdateParam("topic", undefined)}
                  aria-label="Remove topic filter"
                >
                  <X className="h-3 w-3" />
                </button>
              </Badge>
            )}
          </div>
          {hasActiveFilters && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onClearAll}
              className="h-7 px-2 text-xs text-muted-foreground hover:text-foreground"
            >
              Reset filters
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
