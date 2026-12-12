"use client";

import {
  Lock,
  Mail,
  Moon,
  Settings as SettingsIcon,
  Sun,
  User as UserIcon,
} from "lucide-react";

import { HealthStatus } from "@/components/health-status";
import { useTheme } from "@/components/providers/theme-provider";
import { AppShell } from "@/components/shell/AppShell";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useMeQuery } from "@/hooks/use-meta";
import { getInitials } from "@/lib/time";
import { cn } from "cn";

const COMING_SOON_SECTIONS = [
  {
    title: "Team & Workspace Members",
    description:
      "Invite teammates, configure channel permissions, and manage shared access.",
  },
  {
    title: "Notifications & Digests",
    description:
      "Email and Slack recap delivery preferences after meetings end.",
  },
  {
    title: "Audio & Recording Defaults",
    description:
      "Default capture language, auto-join behavior, and retention policies.",
  },
];

export default function SettingsPage() {
  const { data: user, isLoading, isError } = useMeQuery();
  const { theme, setTheme } = useTheme();

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <SettingsIcon className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-foreground">
              Settings
            </h1>
            <p className="text-xs text-muted-foreground">
              Signed-in profile, appearance, and workspace status
            </p>
          </div>
        </div>

        <section className="rounded-[10px] border border-border bg-card p-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold text-foreground">
                Appearance
              </h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Choose light or dark workspace theme. Saved across sessions.
              </p>
            </div>
            <div className="inline-flex rounded-lg border border-border bg-muted p-1">
              <Button
                type="button"
                size="xs"
                variant="ghost"
                onClick={() => setTheme("light")}
                className={cn(
                  "px-3",
                  theme === "light"
                    ? "bg-card text-foreground shadow-xs hover:bg-card"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                <Sun className="mr-1.5 h-3.5 w-3.5" />
                Light
              </Button>
              <Button
                type="button"
                size="xs"
                variant="ghost"
                onClick={() => setTheme("dark")}
                className={cn(
                  "px-3",
                  theme === "dark"
                    ? "bg-card text-foreground shadow-xs hover:bg-card"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                <Moon className="mr-1.5 h-3.5 w-3.5" />
                Dark
              </Button>
            </div>
          </div>
        </section>

        <section className="rounded-[10px] border border-border bg-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-foreground">Profile</h2>
            <Badge
              variant="secondary"
              className="bg-muted text-muted-foreground font-normal text-xs"
            >
              Read-only in single-user build
            </Badge>
          </div>

          {isLoading ? (
            <div className="flex items-center gap-4">
              <Skeleton className="h-12 w-12 rounded-full" />
              <div className="space-y-2">
                <Skeleton className="h-4 w-36" />
                <Skeleton className="h-3.5 w-48" />
              </div>
            </div>
          ) : isError || !user ? (
            <p className="text-sm text-destructive">
              Could not load profile from /api/me.
            </p>
          ) : (
            <div className="flex flex-wrap items-center gap-4">
              <Avatar size="lg">
                <AvatarFallback
                  style={{ backgroundColor: user.avatar_color }}
                  className="text-sm font-semibold text-white"
                >
                  {getInitials(user.name)}
                </AvatarFallback>
              </Avatar>
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="text-base font-semibold text-foreground">
                    {user.name}
                  </span>
                  <Badge className="bg-accent text-accent-foreground hover:bg-accent font-normal text-xs">
                    {user.job_title}
                  </Badge>
                </div>
                <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
                  <span className="inline-flex items-center gap-1.5">
                    <Mail className="h-3.5 w-3.5" />
                    {user.email}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <UserIcon className="h-3.5 w-3.5" />
                    Workspace owner (ID #{user.id})
                  </span>
                </div>
              </div>
            </div>
          )}
        </section>

        <HealthStatus />

        <section className="space-y-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Additional workspace settings
          </h2>
          <div className="grid gap-3">
            {COMING_SOON_SECTIONS.map((section) => (
              <div
                key={section.title}
                className="flex items-start justify-between gap-4 rounded-[10px] border border-border bg-card p-4"
              >
                <div className="flex items-start gap-3">
                  <Lock className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
                  <div>
                    <p className="text-sm font-medium text-foreground">
                      {section.title}
                    </p>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {section.description}
                    </p>
                  </div>
                </div>
                <Badge
                  variant="secondary"
                  className="shrink-0 bg-muted text-muted-foreground text-[11px]"
                >
                  Coming soon
                </Badge>
              </div>
            ))}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
