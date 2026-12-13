"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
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
import { Textarea } from "@/components/ui/textarea";
import { useChannelsQuery, useCreateChannelMutation } from "@/hooks/use-meta";

const createChannelSchema = z.object({
  name: z
    .string()
    .transform((v) => v.trim().replace(/\s+/g, " "))
    .refine((v) => v.length > 0, "Channel name is required.")
    .refine(
      (v) => v.length <= 80,
      "Channel name must be 80 characters or fewer.",
    ),
  description: z
    .string()
    .max(280, "Description must be 280 characters or fewer.")
    .optional(),
});

type CreateChannelValues = z.infer<typeof createChannelSchema>;

export function CreateChannelDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { data: channels = [] } = useChannelsQuery();
  const createMutation = useCreateChannelMutation();
  const [serverError, setServerError] = useState<string | null>(null);

  const form = useForm<CreateChannelValues>({
    resolver: zodResolver(createChannelSchema),
    defaultValues: {
      name: "",
      description: "",
    },
  });

  const handleOpenChange = (nextOpen: boolean) => {
    if (!nextOpen) {
      setServerError(null);
      form.reset({ name: "", description: "" });
    }
    onOpenChange(nextOpen);
  };

  const onSubmit = async (values: CreateChannelValues) => {
    setServerError(null);

    const existing = channels.find(
      (ch) => ch.name.trim().toLowerCase() === values.name.toLowerCase(),
    );
    if (existing) {
      const msg = `Channel "${existing.name}" already exists.`;
      form.setError("name", { type: "manual", message: msg });
      setServerError(msg);
      return;
    }

    try {
      const desc = values.description?.trim() ?? "";
      const created = await createMutation.mutateAsync({
        name: values.name,
        description: desc.length > 0 ? desc : null,
      });
      toast.success(`Channel "${created.name}" created.`);
      handleOpenChange(false);
    } catch (error) {
      const msg =
        error instanceof Error ? error.message : "Failed to create channel.";
      setServerError(msg);
      toast.error(msg);
    }
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Create channel</DialogTitle>
          <DialogDescription>
            Organize meetings into a dedicated channel. Clicking a channel in the
            sidebar filters meetings assigned to it.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="channel-name">Channel name</Label>
            <Input
              id="channel-name"
              placeholder="e.g., Customer Calls"
              autoFocus
              {...form.register("name")}
            />
            {form.formState.errors.name && (
              <p className="text-xs text-destructive">
                {form.formState.errors.name.message}
              </p>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="channel-description">
              Description{" "}
              <span className="font-normal text-muted-foreground">
                (optional)
              </span>
            </Label>
            <Textarea
              id="channel-description"
              placeholder="What types of meetings belong in this channel?"
              rows={3}
              {...form.register("description")}
            />
            {form.formState.errors.description && (
              <p className="text-xs text-destructive">
                {form.formState.errors.description.message}
              </p>
            )}
          </div>

          {serverError && !form.formState.errors.name && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
              {serverError}
            </div>
          )}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => handleOpenChange(false)}
              disabled={createMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={createMutation.isPending}
              className="bg-primary text-primary-foreground hover:bg-primary/90"
            >
              {createMutation.isPending && (
                <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
              )}
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
