import { Bot, FileUp, Laptop, Puzzle } from "lucide-react";

import type { MeetingSource } from "@/types/api";

const SOURCE_META: Record<
  MeetingSource,
  { label: string; Icon: typeof Bot; colorClass: string }
> = {
  notetaker: {
    label: "Notetaker",
    Icon: Bot,
    colorClass: "bg-accent text-accent-foreground",
  },
  upload: {
    label: "Upload",
    Icon: FileUp,
    colorClass:
      "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300",
  },
  desktop: {
    label: "Desktop",
    Icon: Laptop,
    colorClass:
      "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300",
  },
  extension: {
    label: "Extension",
    Icon: Puzzle,
    colorClass:
      "bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300",
  },
};

export function SourceIcon({
  source,
  showLabel = false,
}: {
  source: MeetingSource;
  showLabel?: boolean;
}) {
  const meta = SOURCE_META[source] ?? SOURCE_META.notetaker;
  const Icon = meta.Icon;

  if (showLabel) {
    return (
      <span
        className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium ${meta.colorClass}`}
      >
        <Icon className="h-3.5 w-3.5" />
        {meta.label}
      </span>
    );
  }

  return (
    <span
      title={meta.label}
      className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${meta.colorClass}`}
    >
      <Icon className="h-3.5 w-3.5" />
    </span>
  );
}
