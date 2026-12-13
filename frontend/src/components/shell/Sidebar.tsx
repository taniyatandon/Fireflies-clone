"use client";

import {
  Bot,
  FileUp,
  FolderKanban,
  Hash,
  Home,
  Plug,
  Plus,
  Search,
  Settings,
  UserCheck,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useSyncExternalStore } from "react";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { useChannelsQuery, useMeQuery } from "@/hooks/use-meta";
import { getInitials } from "@/lib/time";
import { cn } from "cn";

const emptySubscribe = () => () => {};

export function BrandMark() {
  return (
    <Link href="/meetings" className="flex items-center gap-2.5 px-1">
      <svg
        width="26"
        height="26"
        viewBox="0 0 28 28"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect width="28" height="28" rx="7" fill="#6E49F2" />
        <rect x="7" y="11" width="2.5" height="6" rx="1.25" fill="#FFFFFF" />
        <rect x="11.5" y="7" width="2.5" height="14" rx="1.25" fill="#FFFFFF" />
        <rect x="16" y="9" width="2.5" height="10" rx="1.25" fill="#FFFFFF" />
        <circle cx="21" cy="14" r="1.5" fill="#DDD6FE" />
      </svg>
      <div className="flex flex-col leading-none">
        <span className="text-[15px] font-semibold tracking-tight text-sidebar-foreground">
          Fireflies
        </span>
        <span className="text-[10px] font-medium text-muted-foreground">
          Post-Meeting Notepad
        </span>
      </div>
    </Link>
  );
}

export function Sidebar({
  onAddMeeting,
  onOpenSearch,
  onCreateChannel,
  onNavigate,
}: {
  onAddMeeting: () => void;
  onOpenSearch?: () => void;
  onCreateChannel?: () => void;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const isHydrated = useSyncExternalStore(
    emptySubscribe,
    () => true,
    () => false,
  );
  const { data: channels = [] } = useChannelsQuery();
  const { data: user } = useMeQuery();

  const hostedParam = searchParams.get("hosted");
  const channelParam = searchParams.get("channel");
  const isMeetingsList = pathname === "/meetings";

  const navLinkClass = (active: boolean) =>
    cn(
      "flex items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium transition-colors",
      active
        ? "bg-sidebar-accent text-sidebar-accent-foreground"
        : "text-muted-foreground hover:bg-muted hover:text-sidebar-foreground",
    );

  // Guard async QueryClient cache populated by sibling components before this Suspense boundary hydrates.
  const visibleChannels = isHydrated
    ? channels.filter((ch) => ch.slug !== "uploads")
    : [];
  const activeUser = isHydrated ? user : undefined;
  const userName = activeUser?.name ?? "Alex Morgan";
  const userTitle = activeUser?.job_title ?? "Product Lead";
  const userColor = activeUser?.avatar_color ?? "#6E49F2";

  return (
    <div className="flex h-full flex-col bg-sidebar px-3 py-3.5 text-sidebar-foreground">
      <div className="mb-3.5 px-1">
        <BrandMark />
      </div>

      <Button
        type="button"
        size="sm"
        onClick={() => {
          onNavigate?.();
          onAddMeeting();
        }}
        className="mb-3 w-full justify-center bg-primary text-primary-foreground shadow-xs hover:bg-primary/90"
      >
        <Plus className="mr-1.5 h-4 w-4" />
        Add meeting
      </Button>

      <nav className="flex-1 space-y-4 overflow-y-auto pr-0.5">
        <div className="space-y-0.5">
          <Link
            href="/meetings"
            onClick={onNavigate}
            className={navLinkClass(
              isMeetingsList && !hostedParam && !channelParam,
            )}
          >
            <span className="flex items-center gap-2.5">
              <Home className="h-4 w-4" />
              Meetings
            </span>
          </Link>
          <button
            type="button"
            onClick={() => {
              onNavigate?.();
              onOpenSearch?.();
            }}
            className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-sidebar-foreground"
          >
            <span className="flex items-center gap-2.5">
              <Search className="h-4 w-4" />
              Search
            </span>
            <kbd className="whitespace-nowrap rounded border border-border bg-muted px-1.5 py-0.5 font-sans text-[10px] font-medium text-muted-foreground">
              Ctrl K
            </kbd>
          </button>
          <Link
            href="/meetings?hosted=me"
            onClick={onNavigate}
            className={navLinkClass(isMeetingsList && hostedParam === "me")}
          >
            <span className="flex items-center gap-2.5">
              <UserCheck className="h-4 w-4" />
              My meetings
            </span>
          </Link>
          <Link
            href="/meetings?hosted=shared"
            onClick={onNavigate}
            className={navLinkClass(isMeetingsList && hostedParam === "shared")}
          >
            <span className="flex items-center gap-2.5">
              <Users className="h-4 w-4" />
              Shared with me
            </span>
          </Link>
          <Link
            href="/uploads"
            onClick={onNavigate}
            className={navLinkClass(pathname === "/uploads")}
          >
            <span className="flex items-center gap-2.5">
              <FileUp className="h-4 w-4" />
              Uploads
            </span>
          </Link>
        </div>

        <div className="space-y-0.5">
          <div className="flex items-center justify-between px-2.5 pb-1">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              <FolderKanban className="h-3 w-3" />
              Channels
            </p>
            <button
              type="button"
              onClick={() => {
                onNavigate?.();
                onCreateChannel?.();
              }}
              aria-label="Create channel"
              title="Create channel"
              className="flex h-5 w-5 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-sidebar-foreground"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>
          {visibleChannels.map((ch) => (
            <Link
              key={ch.slug}
              href={`/meetings?channel=${ch.slug}`}
              onClick={onNavigate}
              className={navLinkClass(
                isMeetingsList && channelParam === ch.slug,
              )}
            >
              <span className="flex items-center gap-2.5">
                <Hash className="h-3.5 w-3.5 opacity-75" />
                {ch.name}
              </span>
            </Link>
          ))}
        </div>

        <Separator className="bg-sidebar-border" />

        <div className="space-y-0.5">
          <p className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Workspace
          </p>
          <Link
            href="/notetaker"
            onClick={onNavigate}
            className={navLinkClass(pathname === "/notetaker")}
          >
            <span className="flex items-center gap-2.5">
              <Bot className="h-4 w-4" />
              Live Notetaker
            </span>
            <Badge
              variant="secondary"
              className="bg-muted text-muted-foreground px-1.5 py-0 text-[10px] font-medium"
            >
              Soon
            </Badge>
          </Link>
          <Link
            href="/integrations"
            onClick={onNavigate}
            className={navLinkClass(pathname === "/integrations")}
          >
            <span className="flex items-center gap-2.5">
              <Plug className="h-4 w-4" />
              Integrations
            </span>
          </Link>
          <Link
            href="/settings"
            onClick={onNavigate}
            className={navLinkClass(pathname === "/settings")}
          >
            <span className="flex items-center gap-2.5">
              <Settings className="h-4 w-4" />
              Settings
            </span>
          </Link>
        </div>
      </nav>

      <div className="mt-3 border-t border-sidebar-border pt-3">
        <Link
          href="/settings"
          onClick={onNavigate}
          className="flex items-center gap-2.5 rounded-lg px-2 py-1.5 transition-colors hover:bg-muted"
        >
          <Avatar size="sm">
            <AvatarFallback
              style={{ backgroundColor: userColor }}
              className="text-[10px] font-semibold text-white"
            >
              {getInitials(userName)}
            </AvatarFallback>
          </Avatar>
          <div className="min-w-0 flex-1 leading-tight">
            <p className="truncate text-xs font-medium text-sidebar-foreground">
              {userName}
            </p>
            <p className="truncate text-[11px] text-muted-foreground">
              {userTitle}
            </p>
          </div>
        </Link>
      </div>
    </div>
  );
}
