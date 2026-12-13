"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Controller, useFieldArray, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  useMeetingDetailQuery,
  usePatchMeetingMutation,
} from "@/hooks/use-meetings";
import { useChannelsQuery } from "@/hooks/use-meta";

const editSchema = z.object({
  title: z.string().trim().min(1, "Title is required.").max(255),
  channel_slug: z.string().min(1),
  participants: z.array(
    z.object({
      id: z.number().nullable().optional(),
      name: z.string().trim().min(1, "Participant name is required.").max(120),
      email: z.string().nullable().optional(),
      role: z.enum(["host", "guest"]),
    }),
  ),
});

type EditValues = z.infer<typeof editSchema>;

export function EditMeetingDialog({
  meetingId,
  open,
  onOpenChange,
}: {
  meetingId: number | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { data: detail, isLoading } = useMeetingDetailQuery(
    open && meetingId ? meetingId : 0,
  );
  const { data: channels = [] } = useChannelsQuery();
  const patchMutation = usePatchMeetingMutation(meetingId ?? 0);
  const [serverError, setServerError] = useState<string | null>(null);

  const form = useForm<EditValues>({
    resolver: zodResolver(editSchema),
    defaultValues: {
      title: "",
      channel_slug: "product",
      participants: [],
    },
  });

  const { fields, append, remove } = useFieldArray({
    control: form.control,
    name: "participants",
  });

  useEffect(() => {
    if (detail && open) {
      form.reset({
        title: detail.title,
        channel_slug: detail.channel.slug,
        participants: detail.participants.map((p) => ({
          id: p.id,
          name: p.name,
          email: p.email,
          role: p.role,
        })),
      });
    }
  }, [detail, open, form]);

  const handleOpenChange = (nextOpen: boolean) => {
    if (!nextOpen) {
      setServerError(null);
    }
    onOpenChange(nextOpen);
  };

  const onSubmit = async (values: EditValues) => {
    if (!meetingId) return;
    setServerError(null);
    try {
      await patchMutation.mutateAsync({
        title: values.title.trim(),
        channel_slug: values.channel_slug,
        participants: values.participants.map((p) => ({
          id: p.id ?? undefined,
          name: p.name.trim(),
          email: p.email?.trim() ? p.email.trim() : null,
          role: p.role,
        })),
      });
      toast.success("Meeting updated.");
      onOpenChange(false);
    } catch (error) {
      const msg =
        error instanceof Error ? error.message : "Failed to update meeting.";
      setServerError(msg);
      toast.error(msg);
    }
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-lg max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Edit meeting</DialogTitle>
          <DialogDescription>
            Update the meeting title, channel, actual host, or participants.
            {detail?.created_by && (
              <>
                {" "}
                Created by <span className="font-medium text-foreground">{detail.created_by}</span>{" "}
                (editing host or participants does not change the creator).
              </>
            )}
          </DialogDescription>
        </DialogHeader>

        {isLoading ? (
          <div className="flex items-center justify-center py-8 text-sm text-muted-foreground">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-accent-foreground" />
            Loading meeting details...
          </div>
        ) : (
          <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="edit-meeting-title">Title</Label>
              <Input
                id="edit-meeting-title"
                {...form.register("title")}
              />
              {form.formState.errors.title && (
                <p className="text-xs text-destructive">
                  {form.formState.errors.title.message}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label>Channel</Label>
              <Controller
                control={form.control}
                name="channel_slug"
                render={({ field }) => (
                  <Select
                    value={field.value}
                    onValueChange={(v) => field.onChange(v ?? "product")}
                  >
                    <SelectTrigger className="w-full bg-card">
                      <SelectValue>
                        {channels.find((ch) => ch.slug === field.value)?.name ??
                          field.value}
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      {channels.map((ch) => (
                        <SelectItem key={ch.slug} value={ch.slug}>
                          {ch.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label>Participants</Label>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    append({ id: null, name: "", email: null, role: "guest" })
                  }
                  className="h-7 px-2 text-xs text-accent-foreground hover:bg-accent"
                >
                  <Plus className="mr-1 h-3.5 w-3.5" />
                  Add participant
                </Button>
              </div>

              <div className="space-y-2">
                {fields.map((fieldItem, idx) => (
                  <div key={fieldItem.id} className="flex items-center gap-2">
                    <Input
                      placeholder="Full name"
                      {...form.register(`participants.${idx}.name`)}
                      className="flex-1"
                    />
                    <Controller
                      control={form.control}
                      name={`participants.${idx}.role`}
                      render={({ field }) => (
                        <Select
                          value={field.value}
                          onValueChange={(v) => {
                            const nextRole = (v ?? "guest") as "host" | "guest";
                            if (nextRole === "host") {
                              fields.forEach((_, otherIdx) => {
                                if (otherIdx !== idx) {
                                  form.setValue(`participants.${otherIdx}.role`, "guest");
                                }
                              });
                            }
                            field.onChange(nextRole);
                          }}
                        >
                          <SelectTrigger className="w-[95px] bg-card text-xs">
                            <SelectValue>
                              {field.value === "host" ? "Host" : "Guest"}
                            </SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="host">Host</SelectItem>
                            <SelectItem value="guest">Guest</SelectItem>
                          </SelectContent>
                        </Select>
                      )}
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => remove(idx)}
                      aria-label="Remove participant"
                      className="text-muted-foreground hover:text-destructive"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                ))}
              </div>
              {form.formState.errors.participants && (
                <p className="text-xs text-destructive">
                  Every participant must have a name.
                </p>
              )}
            </div>

            {serverError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
                {serverError}
              </div>
            )}

            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => onOpenChange(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={patchMutation.isPending}
                className="bg-primary text-primary-foreground hover:bg-primary/90"
              >
                {patchMutation.isPending && (
                  <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                )}
                Save changes
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
