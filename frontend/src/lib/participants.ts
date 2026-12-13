const NON_PARTICIPANT_LABELS = new Set([
  "date",
  "time",
  "title",
  "meeting",
  "host",
  "organizer",
  "participant",
  "participants",
  "attendee",
  "attendees",
  "location",
  "agenda",
  "topic",
  "topics",
  "duration",
  "channel",
  "source",
  "guest",
  "speaker",
  "moderator",
  "facilitator",
  "unknown",
  "none",
  "n/a",
  "na",
  "tbd",
  "unassigned",
]);

function normalizeWordCasing(word: string): string {
  const parts = word.split(/([-'])/);
  return parts
    .map((part) => {
      if (!part || part === "-" || part === "'") {
        return part;
      }
      const hasUpper = /[A-Z]/.test(part);
      const hasLower = /[a-z]/.test(part);
      const firstIsUpper = /^[A-Z]/.test(part);
      if (hasUpper && hasLower && firstIsUpper) {
        return part;
      }
      return part.charAt(0).toUpperCase() + part.slice(1).toLowerCase();
    })
    .join("");
}

export function normalizeParticipantName(raw: string): string | null {
  const collapsed = raw.trim().replace(/\s+/g, " ");
  if (!collapsed) {
    return null;
  }
  if (NON_PARTICIPANT_LABELS.has(collapsed.toLowerCase())) {
    return null;
  }
  const normalized = collapsed
    .split(" ")
    .map(normalizeWordCasing)
    .join(" ");
  if (NON_PARTICIPANT_LABELS.has(normalized.toLowerCase())) {
    return null;
  }
  return normalized;
}

export function dedupeParticipantNames(rawNames: Iterable<string>): string[] {
  const byLower = new Map<string, string>();
  for (const raw of rawNames) {
    const normalized = normalizeParticipantName(raw);
    if (!normalized) {
      continue;
    }
    const key = normalized.toLowerCase();
    if (!byLower.has(key)) {
      byLower.set(key, normalized);
    }
  }
  return Array.from(byLower.values()).sort((a, b) => a.localeCompare(b));
}
