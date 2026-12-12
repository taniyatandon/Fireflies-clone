"use client";

import { Moon, Plug, Settings, Sun, User as UserIcon } from "lucide-react";
import Link from "next/link";

import { useTheme } from "@/components/providers/theme-provider";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useMeQuery } from "@/hooks/use-meta";
import { getInitials } from "@/lib/time";

export function UserMenu() {
  const { data: user } = useMeQuery();
  const { theme, toggleTheme } = useTheme();

  const displayName = user?.name ?? "Alex Morgan";
  const displayEmail = user?.email ?? "alex@example.com";
  const avatarColor = user?.avatar_color ?? "#6E49F2";

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <button
            type="button"
            className="flex items-center gap-2 rounded-lg px-2 py-1 text-left transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        }
      >
        <Avatar size="sm">
          <AvatarFallback
            style={{ backgroundColor: avatarColor }}
            className="text-[11px] font-medium text-white"
          >
            {getInitials(displayName)}
          </AvatarFallback>
        </Avatar>
        <span className="hidden text-sm font-medium text-foreground sm:inline">
          {displayName}
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="font-normal">
            <div className="flex flex-col space-y-0.5">
              <span className="text-sm font-medium text-foreground">
                {displayName}
              </span>
              <span className="text-xs text-muted-foreground">
                {displayEmail}
              </span>
            </div>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={toggleTheme}>
          {theme === "dark" ? (
            <Sun className="h-4 w-4 text-muted-foreground" />
          ) : (
            <Moon className="h-4 w-4 text-muted-foreground" />
          )}
          <span>
            {theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          </span>
        </DropdownMenuItem>
        <DropdownMenuItem render={<Link href="/settings" />}>
          <Settings className="h-4 w-4 text-muted-foreground" />
          <span>Settings</span>
        </DropdownMenuItem>
        <DropdownMenuItem render={<Link href="/integrations" />}>
          <Plug className="h-4 w-4 text-muted-foreground" />
          <span>Integrations</span>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled>
          <UserIcon className="h-4 w-4 text-muted-foreground" />
          <span className="text-xs text-muted-foreground">
            Single-user workspace
          </span>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
