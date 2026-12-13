"use client";

import { AlertCircle, CalendarX2, Plus, RefreshCw } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";

import { DeleteMeetingDialog } from "@/components/meetings/DeleteMeetingDialog";
import { DetailsDrawer } from "@/components/meetings/DetailsDrawer";
import { EditMeetingDialog } from "@/components/meetings/EditMeetingDialog";
import { MeetingFilters } from "@/components/meetings/MeetingFilters";
import { MeetingForm } from "@/components/meetings/MeetingForm";
import { MeetingGroup } from "@/components/meetings/MeetingGroup";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useMeetingsQuery } from "@/hooks/use-meetings";
import { useChannelsQuery } from "@/hooks/use-meta";
import { dedupeParticipantNames } from "@/lib/participants";
import { getDateGroupLabel } from "@/lib/time";
import type { MeetingListItem, MeetingsQueryParams } from "@/types/api";

const emptySubscribe = () => () => {};

export function MeetingList() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const urlQ = searchParams.get("q") ?? "";
  const [searchInput, setSearchInput] = useState(urlQ);
  const [lastUrlQ, setLastUrlQ] = useState(urlQ);

  if (urlQ !== lastUrlQ) {
    setLastUrlQ(urlQ);
    setSearchInput(urlQ);
  }

  useEffect(() => {
    const timer = setTimeout(() => {
      if (searchInput !== urlQ) {
        const next = new URLSearchParams(searchParams.toString());
        if (searchInput.trim()) {
          next.set("q", searchInput.trim());
        } else {
          next.delete("q");
        }
        const qs = next.toString();
        router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
      }
    }, 220);
    return () => clearTimeout(timer);
  }, [searchInput, urlQ, searchParams, pathname, router]);

  const queryParams: MeetingsQueryParams = useMemo(
    () => ({
      q: searchParams.get("q") ?? undefined,
      participant: searchParams.get("participant") ?? undefined,
      date: searchParams.get("date") ?? undefined,
      duration: searchParams.get("duration") ?? undefined,
      source: searchParams.get("source") ?? undefined,
      channel: searchParams.get("channel") ?? undefined,
      hosted: searchParams.get("hosted") ?? undefined,
      topic: searchParams.get("topic") ?? undefined,
      sort: (searchParams.get("sort") as "newest" | "oldest") ?? undefined,
    }),
    [searchParams],
  );

  const { data: meetings = [], isLoading, isError, error, refetch } =
    useMeetingsQuery(queryParams);
  const { data: channels = [] } = useChannelsQuery();
  const isHydrated = useSyncExternalStore(
    emptySubscribe,
    () => true,
    () => false
  );
  const hydratedChannels = useMemo(
    () => (isHydrated ? channels : []),
    [isHydrated, channels]
  );

  const [detailsMeeting, setDetailsMeeting] = useState<MeetingListItem | null>(
    null,
  );
  const [editMeetingId, setEditMeetingId] = useState<number | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<MeetingListItem | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const updateParam = (
    key: keyof MeetingsQueryParams,
    value: string | undefined,
  ) => {
    const next = new URLSearchParams(searchParams.toString());
    if (value && value.trim()) {
      next.set(key, value.trim());
    } else {
      next.delete(key);
    }
    const qs = next.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  const clearAllFilters = () => {
    setSearchInput("");
    router.replace(pathname, { scroll: false });
  };

  const participantOptions = useMemo(() => {
    const rawNames: string[] = [];
    for (const m of meetings) {
      for (const p of m.participants) {
        rawNames.push(p.name);
      }
    }
    if (queryParams.participant) {
      rawNames.push(queryParams.participant);
    }
    return dedupeParticipantNames(rawNames);
  }, [meetings, queryParams.participant]);

  const topicOptions = useMemo(() => {
    const topics = new Set<string>();
    for (const m of meetings) {
      for (const t of m.topics) {
        topics.add(t);
      }
    }
    if (queryParams.topic) {
      topics.add(queryParams.topic);
    }
    return Array.from(topics).sort((a, b) => a.localeCompare(b));
  }, [meetings, queryParams.topic]);

  const grouped = useMemo(() => {
    const groups: { label: string; items: MeetingListItem[] }[] = [];
    const indexByLabel = new Map<string, number>();
    for (const meeting of meetings) {
      const label = getDateGroupLabel(meeting.started_at);
      const idx = indexByLabel.get(label);
      if (idx === undefined) {
        indexByLabel.set(label, groups.length);
        groups.push({ label, items: [meeting] });
      } else {
        groups[idx].items.push(meeting);
      }
    }
    return groups;
  }, [meetings]);

  const pageTitle = useMemo(() => {
    if (queryParams.channel) {
      const ch = hydratedChannels.find((c) => c.slug === queryParams.channel);
      return ch ? `#${ch.name}` : `#${queryParams.channel}`;
    }
    if (queryParams.hosted === "me") return "My meetings";
    if (queryParams.hosted === "shared") return "Shared with me";
    return "All meetings";
  }, [queryParams.channel, queryParams.hosted, hydratedChannels]);

  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-2.5">
          <h1 className="text-lg font-semibold tracking-tight text-foreground">
            {pageTitle}
          </h1>
          <span className="text-xs text-muted-foreground">
            {isLoading
              ? "Loading..."
              : `${meetings.length} meeting${meetings.length === 1 ? "" : "s"}`}
          </span>
        </div>
      </div>

      <MeetingFilters
        searchValue={searchInput}
        onSearchChange={setSearchInput}
        params={queryParams}
        onUpdateParam={updateParam}
        onClearAll={clearAllFilters}
        participantOptions={participantOptions}
        topicOptions={topicOptions}
        channels={hydratedChannels}
      />

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="flex items-center justify-between rounded-[10px] border border-border bg-card p-4"
            >
              <div className="flex items-center gap-3">
                <Skeleton className="h-7 w-7 rounded-lg" />
                <div className="space-y-2">
                  <Skeleton className="h-4 w-48" />
                  <Skeleton className="h-3 w-72" />
                </div>
              </div>
              <Skeleton className="h-6 w-20 rounded-full" />
            </div>
          ))}
        </div>
      ) : isError ? (
        <div className="flex flex-col items-center justify-center rounded-[10px] border border-destructive/30 bg-card px-6 py-12 text-center">
          <AlertCircle className="mb-3 h-8 w-8 text-destructive" />
          <p className="text-sm font-medium text-foreground">
            Could not load meetings
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {error instanceof Error ? error.message : "Backend request failed."}
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => refetch()}
            className="mt-4"
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Retry
          </Button>
        </div>
      ) : meetings.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-[10px] border border-border bg-card px-6 py-14 text-center">
          <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-accent text-accent-foreground">
            <CalendarX2 className="h-5 w-5" />
          </div>
          <p className="text-sm font-semibold text-foreground">
            No meetings match these filters
          </p>
          <p className="mt-1 max-w-sm text-xs text-muted-foreground">
            Try clearing your search or filters, or paste/upload a transcript to
            create a new meeting.
          </p>
          <div className="mt-4 flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={clearAllFilters}
            >
              Reset filters
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => setCreateOpen(true)}
              className="bg-primary text-primary-foreground hover:bg-primary/90"
            >
              <Plus className="mr-1.5 h-3.5 w-3.5" />
              Add meeting
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          {grouped.map((group) => (
            <MeetingGroup
              key={group.label}
              label={group.label}
              meetings={group.items}
              selectedMeetingId={detailsMeeting?.id ?? editMeetingId}
              onTopicClick={(topic) => updateParam("topic", topic)}
              onDetails={(m) => setDetailsMeeting(m)}
              onEdit={(m) => setEditMeetingId(m.id)}
              onDelete={(m) => setDeleteTarget(m)}
            />
          ))}
        </div>
      )}

      <DetailsDrawer
        meeting={detailsMeeting}
        open={detailsMeeting !== null}
        onOpenChange={(open) => {
          if (!open) setDetailsMeeting(null);
        }}
      />

      <EditMeetingDialog
        meetingId={editMeetingId}
        open={editMeetingId !== null}
        onOpenChange={(open) => {
          if (!open) setEditMeetingId(null);
        }}
      />

      <DeleteMeetingDialog
        meetingId={deleteTarget?.id ?? null}
        meetingTitle={deleteTarget?.title ?? ""}
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
      />

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Add meeting</DialogTitle>
            <DialogDescription>
              Paste or upload a transcript to create a meeting with extractive
              notes.
            </DialogDescription>
          </DialogHeader>
          <MeetingForm
            defaultChannel={queryParams.channel ?? "uploads"}
            onCancel={() => setCreateOpen(false)}
            onSuccess={(id) => {
              setCreateOpen(false);
              router.push(`/meetings/${id}`);
            }}
          />
        </DialogContent>
      </Dialog>
    </div>
  );
}
