"use client";

import { Menu, Moon, Plus, Search, Sun } from "lucide-react";

import { useTheme } from "@/components/providers/theme-provider";
import { UserMenu } from "@/components/shell/UserMenu";
import { Button } from "@/components/ui/button";

export function TopBar({
  onOpenMobileNav,
  onOpenCommandSearch,
  onAddMeeting,
}: {
  onOpenMobileNav: () => void;
  onOpenCommandSearch: () => void;
  onAddMeeting: () => void;
}) {
  const { toggleTheme } = useTheme();

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-border bg-card px-4 lg:px-6">
      <div className="flex flex-1 max-w-xl items-center gap-2.5">
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          onClick={onOpenMobileNav}
          className="lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="h-5 w-5" />
        </Button>

        <button
          type="button"
          onClick={onOpenCommandSearch}
          className="flex h-9 w-full max-w-md items-center justify-between rounded-lg border border-border bg-muted/70 px-3 text-xs text-muted-foreground transition-colors hover:border-ring/40 hover:bg-muted"
        >
          <span className="flex items-center gap-2 truncate">
            <Search className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">Search meetings & transcripts...</span>
          </span>
          <kbd className="hidden rounded border border-border bg-card px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground sm:inline-block">
            Ctrl K
          </kbd>
        </button>
      </div>

      <div className="flex items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={onAddMeeting}
          className="hidden border-border text-foreground sm:inline-flex"
        >
          <Plus className="mr-1.5 h-3.5 w-3.5 text-accent-foreground" />
          Import transcript
        </Button>

        <Button
          type="button"
          size="icon-sm"
          variant="ghost"
          onClick={toggleTheme}
          aria-label="Toggle theme"
          title="Switch light / dark theme"
          className="text-muted-foreground hover:text-foreground"
        >
          <Moon className="h-4 w-4 dark:hidden" />
          <Sun className="hidden h-4 w-4 dark:block" />
        </Button>

        <UserMenu />
      </div>
    </header>
  );
}
