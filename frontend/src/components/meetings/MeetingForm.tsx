"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { FileText, FileUp, Info, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type ChangeEvent } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  useCreateMeetingMutation,
  useUploadMeetingMutation,
} from "@/hooks/use-meetings";
import { useChannelsQuery } from "@/hooks/use-meta";
import { dedupeParticipantNames, normalizeParticipantName } from "@/lib/participants";
import type { TranscriptFormat } from "@/types/api";

const MAX_BYTES = 2_000_000;

const meetingFormSchema = z.object({
  title: z.string().trim().min(1, "Meeting title is required.").max(255),
  started_at: z.string().min(1, "Start date and time is required."),
  channel_slug: z.string().min(1, "Channel is required."),
  hostName: z.string().max(120),
  participantsText: z.string(),
  transcript_format: z.enum(["plaintext", "vtt", "json"]),
  transcript: z.string(),
});

type MeetingFormValues = z.infer<typeof meetingFormSchema>;

function localDatetimeDefault(): string {
  const now = new Date();
  const offsetMs = now.getTimezoneOffset() * 60_000;
  return new Date(now.getTime() - offsetMs).toISOString().slice(0, 16);
}

const SAMPLE_PLAINTEXT = `Alex Morgan: Let's review the beta launch milestones for Friday.
Priya Shah: I will finish the export integration tests by Wednesday afternoon.
Jordan Lee: We should run a quick design QA pass tomorrow morning.`;

export function MeetingForm({
  defaultChannel = "uploads",
  onSuccess,
  onCancel,
}: {
  defaultChannel?: string;
  onSuccess?: (meetingId: number) => void;
  onCancel?: () => void;
}) {
  const router = useRouter();
  const { data: channels = [] } = useChannelsQuery();
  const createMutation = useCreateMeetingMutation();
  const uploadMutation = useUploadMeetingMutation();

  const [mode, setMode] = useState<"paste" | "upload">("paste");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);

  const form = useForm<MeetingFormValues>({
    resolver: zodResolver(meetingFormSchema),
    defaultValues: {
      title: "",
      started_at: localDatetimeDefault(),
      channel_slug: defaultChannel,
      hostName: "",
      participantsText: "",
      transcript_format: "plaintext",
      transcript: "",
    },
  });

  const isPending = createMutation.isPending || uploadMutation.isPending;

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    setServerError(null);
    const file = event.target.files?.[0] ?? null;
    if (!file) {
      setSelectedFile(null);
      return;
    }

    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".txt") && !lower.endsWith(".vtt") && !lower.endsWith(".json")) {
      setServerError("Upload a .txt, .vtt, or .json transcript.");
      setSelectedFile(null);
      return;
    }
    if (file.size > MAX_BYTES) {
      setServerError("This transcript is larger than 2 MB.");
      setSelectedFile(null);
      return;
    }

    setSelectedFile(file);
    if (!form.getValues("title").trim()) {
      const baseName = file.name
        .replace(/\.(txt|vtt|json)$/i, "")
        .replace(/[-_]+/g, " ");
      form.setValue("title", baseName.trim());
    }
  };

  const onSubmit = async (values: MeetingFormValues) => {
    setServerError(null);
    const participants = dedupeParticipantNames(values.participantsText.split(","));
    const cleanedHost = values.hostName.trim()
      ? (normalizeParticipantName(values.hostName) ?? "")
      : "";
    const startedIso = new Date(values.started_at).toISOString();

    try {
      if (mode === "paste") {
        if (!values.transcript.trim()) {
          setServerError("Transcript text is required.");
          return;
        }
        const created = await createMutation.mutateAsync({
          title: values.title.trim(),
          started_at: startedIso,
          channel_slug: values.channel_slug,
          source: "upload",
          host_name: cleanedHost ? cleanedHost : null,
          participants,
          transcript_format: values.transcript_format as TranscriptFormat,
          transcript: values.transcript,
        });
        toast.success(`Created "${created.title}" with extractive notes.`);
        if (onSuccess) {
          onSuccess(created.id);
        } else {
          router.push(`/meetings/${created.id}`);
        }
      } else {
        if (!selectedFile) {
          setServerError("Choose a .txt, .vtt, or .json transcript file to upload.");
          return;
        }
        const formData = new FormData();
        formData.append("title", values.title.trim());
        formData.append("started_at", startedIso);
        formData.append("channel_slug", values.channel_slug);
        formData.append("source", "upload");
        if (cleanedHost) {
          formData.append("host_name", cleanedHost);
        }
        formData.append("participants", JSON.stringify(participants));
        formData.append("file", selectedFile);

        const created = await uploadMutation.mutateAsync(formData);
        toast.success(`Uploaded "${created.title}" and generated extractive notes.`);
        if (onSuccess) {
          onSuccess(created.id);
        } else {
          router.push(`/meetings/${created.id}`);
        }
      }
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "Failed to create meeting.";
      setServerError(message);
      toast.error(message);
    }
  };

  return (
    <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
      <div className="flex items-start gap-2 rounded-lg border border-border bg-muted px-3 py-2 text-xs text-muted-foreground">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent-foreground" />
        <span>
          Audio files are not transcribed in this build. Paste or upload a{" "}
          <code className="font-mono text-foreground">.txt</code>,{" "}
          <code className="font-mono text-foreground">.vtt</code>, or{" "}
          <code className="font-mono text-foreground">.json</code> transcript to
          auto-generate extractive summary, chapters, topics, and action items.
        </span>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="meeting-title">Meeting title</Label>
          <Input
            id="meeting-title"
            placeholder="e.g., Q1 product planning sync"
            {...form.register("title")}
          />
          {form.formState.errors.title && (
            <p className="text-xs text-destructive">
              {form.formState.errors.title.message}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="meeting-started-at">Date & time</Label>
          <Input
            id="meeting-started-at"
            type="datetime-local"
            {...form.register("started_at")}
          />
          {form.formState.errors.started_at && (
            <p className="text-xs text-destructive">
              {form.formState.errors.started_at.message}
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
                onValueChange={(val) => field.onChange(val ?? "uploads")}
              >
                <SelectTrigger className="w-full bg-card">
                  <SelectValue>
                    {channels.find((ch) => ch.slug === field.value)?.name ??
                      field.value}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {channels.length > 0 ? (
                    channels.map((ch) => (
                      <SelectItem key={ch.slug} value={ch.slug}>
                        {ch.name}
                      </SelectItem>
                    ))
                  ) : (
                    <>
                      <SelectItem value="uploads">Uploads</SelectItem>
                      <SelectItem value="product">Product</SelectItem>
                      <SelectItem value="sales">Sales</SelectItem>
                      <SelectItem value="engineering">Engineering</SelectItem>
                      <SelectItem value="interviews">Interviews</SelectItem>
                    </>
                  )}
                </SelectContent>
              </Select>
            )}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="meeting-host-name">
            Actual host{" "}
            <span className="font-normal text-muted-foreground">
              (optional)
            </span>
          </Label>
          <Input
            id="meeting-host-name"
            placeholder="e.g., Priya (leave blank if unknown)"
            {...form.register("hostName")}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="meeting-participants">
            Participants{" "}
            <span className="font-normal text-muted-foreground">
              (optional, comma-separated)
            </span>
          </Label>
          <Input
            id="meeting-participants"
            placeholder="Leave blank to detect from transcript"
            {...form.register("participantsText")}
          />
        </div>
      </div>

      <Tabs
        value={mode}
        onValueChange={(val) => {
          setMode(val as "paste" | "upload");
          setServerError(null);
        }}
        className="w-full"
      >
        <TabsList className="grid w-full grid-cols-2">
          <TabsTrigger value="paste">
            <FileText className="mr-1.5 h-3.5 w-3.5" />
            Paste transcript
          </TabsTrigger>
          <TabsTrigger value="upload">
            <FileUp className="mr-1.5 h-3.5 w-3.5" />
            Upload file
          </TabsTrigger>
        </TabsList>

        <TabsContent value="paste" className="mt-3 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <Label>Format</Label>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 text-xs text-accent-foreground hover:bg-accent hover:text-accent-foreground"
                onClick={() => {
                  form.setValue("transcript_format", "plaintext");
                  form.setValue("transcript", SAMPLE_PLAINTEXT);
                  if (!form.getValues("title").trim()) {
                    form.setValue("title", "Friday beta milestone check-in");
                  }
                }}
              >
                Insert sample
              </Button>
              <Controller
                control={form.control}
                name="transcript_format"
                render={({ field }) => (
                  <Select
                    value={field.value}
                    onValueChange={(val) =>
                      field.onChange((val ?? "plaintext") as TranscriptFormat)
                    }
                  >
                    <SelectTrigger className="h-8 w-[140px] bg-card text-xs">
                      <SelectValue>
                        {field.value === "plaintext"
                          ? "Plain text"
                          : field.value === "vtt"
                            ? "WebVTT (.vtt)"
                            : "JSON cues"}
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="plaintext">Plain text</SelectItem>
                      <SelectItem value="vtt">WebVTT (.vtt)</SelectItem>
                      <SelectItem value="json">JSON cues</SelectItem>
                    </SelectContent>
                  </Select>
                )}
              />
            </div>
          </div>

          <Textarea
            rows={7}
            placeholder={"Alex Morgan: We should ship the beta on Friday.\nPriya Shah: I will update the release notes."}
            className="font-mono text-xs leading-relaxed"
            {...form.register("transcript")}
          />
        </TabsContent>

        <TabsContent value="upload" className="mt-3 space-y-2">
          <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-border bg-muted/50 px-4 py-6 text-center transition-colors hover:border-ring hover:bg-accent/40">
            <FileUp className="mb-2 h-6 w-6 text-accent-foreground" />
            <span className="text-sm font-medium text-foreground">
              {selectedFile
                ? selectedFile.name
                : "Choose a .txt, .vtt, or .json transcript"}
            </span>
            <span className="mt-1 text-xs text-muted-foreground">
              {selectedFile
                ? `${(selectedFile.size / 1024).toFixed(1)} KB`
                : "Max 2 MB · UTF-8 encoded"}
            </span>
            <input
              type="file"
              accept=".txt,.vtt,.json"
              onChange={handleFileChange}
              className="sr-only"
            />
          </label>
        </TabsContent>
      </Tabs>

      {serverError && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          {serverError}
        </div>
      )}

      <div className="flex items-center justify-end gap-2 pt-2">
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button
          type="submit"
          disabled={isPending}
          className="bg-primary text-primary-foreground hover:bg-primary/90"
        >
          {isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {mode === "paste" ? "Create meeting" : "Upload & generate notes"}
        </Button>
      </div>
    </form>
  );
}
