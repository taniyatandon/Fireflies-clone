"use client";

import { Check, Copy, Users } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

export function ShareDialog({
  meetingId,
  meetingTitle,
  open,
  onOpenChange,
}: {
  meetingId: number;
  meetingTitle: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    const url = `${window.location.origin}/meetings/${meetingId}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      toast.success("Meeting link copied to clipboard.");
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error("Could not copy link.");
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <div className="flex items-center gap-2">
            <DialogTitle>Share meeting</DialogTitle>
            <Badge className="bg-accent text-accent-foreground hover:bg-accent text-[11px]">
              Single-user build
            </Badge>
          </div>
          <DialogDescription>
            Team sharing and permission invites are not available in this build.
            You can copy the direct link to{" "}
            <span className="font-medium text-foreground">{meetingTitle}</span>.
          </DialogDescription>
        </DialogHeader>

        <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-muted/70 p-3">
          <div className="flex items-center gap-2.5 text-xs text-muted-foreground">
            <Users className="h-4 w-4 text-accent-foreground" />
            <span>Team access controls are coming soon.</span>
          </div>
          <Button
            type="button"
            size="sm"
            onClick={handleCopy}
            className="shrink-0 bg-primary text-primary-foreground hover:bg-primary/90"
          >
            {copied ? (
              <Check className="mr-1.5 h-3.5 w-3.5" />
            ) : (
              <Copy className="mr-1.5 h-3.5 w-3.5" />
            )}
            Copy link
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
