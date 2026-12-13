"use client";

import { useRouter } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";

import { MeetingForm } from "@/components/meetings/MeetingForm";
import { CommandSearch } from "@/components/shell/CommandSearch";
import { CreateChannelDialog } from "@/components/shell/CreateChannelDialog";
import { Sidebar } from "@/components/shell/Sidebar";
import { TopBar } from "@/components/shell/TopBar";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { cn } from "cn";

function SidebarFallback() {
  return <div className="h-full w-full bg-sidebar" />;
}

export function AppShell({
  children,
  fullHeight = false,
}: {
  children: ReactNode;
  fullHeight?: boolean;
}) {
  const router = useRouter();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [createChannelOpen, setCreateChannelOpen] = useState(false);

  return (
    <div
      className={cn(
        "flex w-full bg-background text-foreground",
        fullHeight
          ? "min-h-screen lg:h-screen lg:overflow-hidden"
          : "min-h-screen",
      )}
    >
      <aside className="hidden w-[232px] shrink-0 border-r border-sidebar-border bg-sidebar lg:sticky lg:top-0 lg:block lg:h-screen">
        <Suspense fallback={<SidebarFallback />}>
          <Sidebar
            onAddMeeting={() => setCreateOpen(true)}
            onOpenSearch={() => setCommandOpen(true)}
            onCreateChannel={() => setCreateChannelOpen(true)}
          />
        </Suspense>
      </aside>

      <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <SheetContent side="left" className="w-[250px] bg-sidebar p-0">
          <SheetTitle className="sr-only">Workspace Navigation</SheetTitle>
          <Suspense fallback={<SidebarFallback />}>
            <Sidebar
              onAddMeeting={() => setCreateOpen(true)}
              onOpenSearch={() => setCommandOpen(true)}
              onCreateChannel={() => setCreateChannelOpen(true)}
              onNavigate={() => setMobileNavOpen(false)}
            />
          </Suspense>
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          onOpenMobileNav={() => setMobileNavOpen(true)}
          onOpenCommandSearch={() => setCommandOpen(true)}
          onAddMeeting={() => setCreateOpen(true)}
        />
        <main
          className={cn(
            "min-w-0 flex-1",
            fullHeight
              ? "min-h-0 flex flex-col lg:overflow-hidden"
              : "p-4 lg:p-6",
          )}
        >
          {children}
        </main>
      </div>

      <CommandSearch open={commandOpen} onOpenChange={setCommandOpen} />

      <CreateChannelDialog
        open={createChannelOpen}
        onOpenChange={setCreateChannelOpen}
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
