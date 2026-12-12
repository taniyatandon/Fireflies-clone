"use client";

import { Tag } from "lucide-react";
import Link from "next/link";

export function TopicList({ topics }: { topics: string[] }) {
  if (topics.length === 0) return null;

  return (
    <section className="space-y-2">
      <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        <Tag className="h-3.5 w-3.5" />
        Topics
      </h2>
      <div className="flex flex-wrap gap-1.5">
        {topics.map((topic) => (
          <Link
            key={topic}
            href={`/meetings?topic=${encodeURIComponent(topic)}`}
            className="rounded-md border border-border bg-muted/70 px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:border-ring/40 hover:bg-accent hover:text-accent-foreground"
          >
            {topic}
          </Link>
        ))}
      </div>
    </section>
  );
}
