"use client";

import { Check, CheckSquare, Clock, Loader2, Pencil, Plus, Trash2, User, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  useCreateActionItemMutation,
  useDeleteActionItemMutation,
  usePatchActionItemMutation,
} from "@/hooks/use-action-items";
import type { ActionItem, Participant } from "@/types/api";
import { cn } from "cn";

const UNASSIGNED = "__unassigned__";
const CUSTOM_LABEL = "__custom__";

export function ActionItemList({
  meetingId,
  items,
  participants,
}: {
  meetingId: number;
  items: ActionItem[];
  participants: Participant[];
}) {
  const createMutation = useCreateActionItemMutation(meetingId);
  const patchMutation = usePatchActionItemMutation(meetingId);
  const deleteMutation = useDeleteActionItemMutation(meetingId);

  const [newText, setNewText] = useState("");
  const [newAssigneeMode, setNewAssigneeMode] = useState<string>(UNASSIGNED);
  const [newCustomLabel, setNewCustomLabel] = useState("");

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [editAssigneeMode, setEditAssigneeMode] = useState<string>(UNASSIGNED);
  const [editCustomLabel, setEditCustomLabel] = useState("");

  const resolveAssigneeDisplay = (mode: string) => {
    if (mode === UNASSIGNED) return "Unassigned";
    if (mode === CUSTOM_LABEL) return "Custom label...";
    return (
      participants.find((p) => String(p.id) === mode)?.name ?? "Unassigned"
    );
  };

  const buildAssigneePayload = (mode: string, customLabel: string) => {
    if (mode === UNASSIGNED) {
      return { assignee_id: null, assignee_label: null };
    }
    if (mode === CUSTOM_LABEL) {
      const cleaned = customLabel.trim();
      return {
        assignee_id: null,
        assignee_label: cleaned.length > 0 ? cleaned : null,
      };
    }
    const idNum = Number(mode);
    if (Number.isFinite(idNum) && idNum > 0) {
      return { assignee_id: idNum, assignee_label: null };
    }
    return { assignee_id: null, assignee_label: null };
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = newText.trim();
    if (!cleaned) return;

    try {
      const assigneePayload = buildAssigneePayload(newAssigneeMode, newCustomLabel);
      await createMutation.mutateAsync({
        text: cleaned,
        ...assigneePayload,
      });
      setNewText("");
      setNewAssigneeMode(UNASSIGNED);
      setNewCustomLabel("");
      toast.success("Action item added.");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Failed to add action item.",
      );
    }
  };

  const handleToggle = async (item: ActionItem, nextCompleted: boolean) => {
    try {
      await patchMutation.mutateAsync({
        itemId: item.id,
        payload: { completed: nextCompleted },
      });
      toast.success(
        nextCompleted
          ? "Action item marked complete."
          : "Action item marked open.",
      );
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Failed to update action item.",
      );
    }
  };

  const startEdit = (item: ActionItem) => {
    setEditingId(item.id);
    setEditText(item.text);
    if (item.assignee_id) {
      setEditAssigneeMode(String(item.assignee_id));
      setEditCustomLabel("");
    } else if (item.assignee_label) {
      setEditAssigneeMode(CUSTOM_LABEL);
      setEditCustomLabel(item.assignee_label);
    } else {
      setEditAssigneeMode(UNASSIGNED);
      setEditCustomLabel("");
    }
  };

  const saveEdit = async (itemId: number) => {
    const cleaned = editText.trim();
    if (!cleaned) {
      toast.error("Action item text cannot be empty.");
      return;
    }
    try {
      const assigneePayload = buildAssigneePayload(
        editAssigneeMode,
        editCustomLabel,
      );
      await patchMutation.mutateAsync({
        itemId,
        payload: {
          text: cleaned,
          ...assigneePayload,
        },
      });
      setEditingId(null);
      toast.success("Action item updated.");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Failed to update action item.",
      );
    }
  };

  const handleDelete = async (itemId: number) => {
    try {
      await deleteMutation.mutateAsync(itemId);
      toast.success("Action item deleted.");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Failed to delete action item.",
      );
    }
  };

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          <CheckSquare className="h-3.5 w-3.5" />
          Action items ({items.filter((i) => !i.completed).length} open)
        </h2>
      </div>

      <div className="space-y-2">
        {items.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-xs text-muted-foreground">
            No action items yet. Add one below.
          </p>
        ) : (
          items.map((item) => {
            const isEditing = editingId === item.id;
            return (
              <div
                key={item.id}
                className="group rounded-lg border border-border bg-card p-2.5 transition-colors hover:border-ring/35"
              >
                {isEditing ? (
                  <div className="space-y-2">
                    <Input
                      value={editText}
                      onChange={(e) => setEditText(e.target.value)}
                      className="h-8 text-sm"
                      autoFocus
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <Select
                        value={editAssigneeMode}
                        onValueChange={(v) =>
                          setEditAssigneeMode(v ?? UNASSIGNED)
                        }
                      >
                        <SelectTrigger className="h-7 w-[160px] text-xs">
                          <SelectValue>
                            {resolveAssigneeDisplay(editAssigneeMode)}
                          </SelectValue>
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value={UNASSIGNED}>Unassigned</SelectItem>
                          {participants.map((p) => (
                            <SelectItem key={p.id} value={String(p.id)}>
                              {p.name}
                            </SelectItem>
                          ))}
                          <SelectItem value={CUSTOM_LABEL}>
                            Custom label...
                          </SelectItem>
                        </SelectContent>
                      </Select>

                      {editAssigneeMode === CUSTOM_LABEL && (
                        <Input
                          value={editCustomLabel}
                          onChange={(e) => setEditCustomLabel(e.target.value)}
                          placeholder="e.g., Legal Team"
                          className="h-7 w-[140px] text-xs"
                        />
                      )}

                      <div className="ml-auto flex items-center gap-1">
                        <Button
                          type="button"
                          size="xs"
                          variant="ghost"
                          onClick={() => setEditingId(null)}
                        >
                          <X className="h-3.5 w-3.5" />
                        </Button>
                        <Button
                          type="button"
                          size="xs"
                          onClick={() => saveEdit(item.id)}
                          disabled={patchMutation.isPending}
                          className="bg-primary text-primary-foreground hover:bg-primary/90"
                        >
                          <Check className="mr-1 h-3 w-3" />
                          Save
                        </Button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-start gap-2.5">
                    <Checkbox
                      checked={item.completed}
                      onCheckedChange={(checked) =>
                        handleToggle(item, Boolean(checked))
                      }
                      aria-label={`Mark "${item.text}" complete`}
                      className="mt-0.5"
                    />
                    <div className="min-w-0 flex-1 space-y-1">
                      <p
                        className={cn(
                          "text-sm leading-snug",
                          item.completed
                            ? "text-muted-foreground line-through"
                            : "text-foreground",
                        )}
                      >
                        {item.text}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {item.display_assignee ? (
                          <Badge
                            variant="secondary"
                            className="bg-accent text-accent-foreground px-2 py-0 text-[11px] font-normal"
                          >
                            <User className="mr-1 h-2.5 w-2.5" />
                            {item.display_assignee}
                          </Badge>
                        ) : (
                          <span className="text-[11px] text-muted-foreground">
                            Unassigned
                          </span>
                        )}
                        {item.due_date_text && (
                          <Badge
                            variant="outline"
                            title={
                              item.due_date
                                ? `Parsed date: ${item.due_date}`
                                : item.due_date_status === "unresolved"
                                  ? "Relative or unresolved deadline"
                                  : undefined
                            }
                            className={cn(
                              "px-2 py-0 text-[11px] font-normal",
                              item.due_date_status === "tentative"
                                ? "border-amber-300/70 text-amber-700 dark:border-amber-700/60 dark:text-amber-300"
                                : "border-border text-muted-foreground",
                            )}
                          >
                            <Clock className="mr-1 h-2.5 w-2.5" />
                            {item.due_date_text}
                            {item.due_date ? ` (${item.due_date})` : ""}
                            {item.due_date_status === "tentative"
                              ? " (tentative)"
                              : ""}
                          </Badge>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-0.5 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        onClick={() => startEdit(item)}
                        aria-label="Edit action item"
                        className="text-muted-foreground hover:text-foreground"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        onClick={() => handleDelete(item.id)}
                        aria-label="Delete action item"
                        className="text-muted-foreground hover:text-destructive"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      <form
        onSubmit={handleCreate}
        className="space-y-2 rounded-lg border border-border bg-muted/60 p-2.5"
      >
        <Input
          value={newText}
          onChange={(e) => setNewText(e.target.value)}
          placeholder="Add an action item..."
          className="h-8 border-border bg-card text-sm"
        />
        <div className="flex flex-wrap items-center gap-2">
          <Select
            value={newAssigneeMode}
            onValueChange={(v) => setNewAssigneeMode(v ?? UNASSIGNED)}
          >
            <SelectTrigger className="h-7 w-[160px] border-border bg-card text-xs">
              <SelectValue>
                {resolveAssigneeDisplay(newAssigneeMode)}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={UNASSIGNED}>Unassigned</SelectItem>
              {participants.map((p) => (
                <SelectItem key={p.id} value={String(p.id)}>
                  {p.name}
                </SelectItem>
              ))}
              <SelectItem value={CUSTOM_LABEL}>Custom label...</SelectItem>
            </SelectContent>
          </Select>

          {newAssigneeMode === CUSTOM_LABEL && (
            <Input
              value={newCustomLabel}
              onChange={(e) => setNewCustomLabel(e.target.value)}
              placeholder="External team or person"
              className="h-7 w-[150px] border-border bg-card text-xs"
            />
          )}

          <Button
            type="submit"
            size="xs"
            disabled={!newText.trim() || createMutation.isPending}
            className="ml-auto bg-primary text-primary-foreground hover:bg-primary/90"
          >
            {createMutation.isPending ? (
              <Loader2 className="mr-1 h-3 w-3 animate-spin" />
            ) : (
              <Plus className="mr-1 h-3 w-3" />
            )}
            Add
          </Button>
        </div>
      </form>
    </section>
  );
}
