from dataclasses import dataclass
import json
import math
import re

MAX_TRANSCRIPT_BYTES = 2_000_000

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".txt": "plaintext",
    ".vtt": "vtt",
    ".json": "json",
}

VALID_FORMATS = {"plaintext", "vtt", "json"}

_VTT_TIMESTAMP_RE = re.compile(r"^(?:(\d{1,3}):)?([0-5]\d):([0-5]\d)\.(\d{3})$")
_VTT_VOICE_RE = re.compile(r"^\s*<v(?:\.[^>\s]+)?\s+([^>]+)>(.*)$", re.IGNORECASE)
_VTT_TAG_RE = re.compile(r"</?[^>]+>")

_LEADING_TS_RE = re.compile(
    r"^\s*[\[\(]?((?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)[\]\)]?\s*(?:[-–—]\s*)?(.*)$"
)
_SRT_TIMING_RE = re.compile(
    r"^\s*((?:\d{1,3}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)\s*-->\s*((?:\d{1,3}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)(?:\s+.*)?$"
)
_ROLE_TAG_RE = re.compile(
    r"\s*\((?:host|guest|organizer|moderator|facilitator|speaker|presenter|interviewer|candidate|attendee|participant|co-host|cohost)\)\s*$",
    re.IGNORECASE,
)
_ROLE_TAG_GROUP = (
    r"(?:\s*\((?i:host|guest|organizer|moderator|facilitator|speaker|presenter|"
    r"interviewer|candidate|attendee|participant|co-host|cohost)\))?"
)
_SPEAKER_PREFIX_RE = re.compile(
    rf"^\s*([A-Za-z0-9][A-Za-z0-9 .,'_-]{{0,60}}?{_ROLE_TAG_GROUP})\s*:\s+(.+)$"
)
_SPEAKER_WITH_TS_RE = re.compile(
    rf"^\s*([A-Za-z0-9][A-Za-z0-9 .,'_-]{{0,60}}?{_ROLE_TAG_GROUP})\s*[\[\(]((?:\d{{1,2}}:)?\d{{1,2}}:\d{{2}}(?:[.,]\d{{1,3}})?)[ \]\)]\s*:\s*(.+)$".replace("[ \\]\\)]", "[\\]\\)]")
)


_METADATA_LINE_RE = re.compile(
    r"^\s*(Meeting\s+Title|Meeting\s+Date|Meeting\s+Time|Meeting\s+Host|Meeting\s+Participants|Date|Time|Title|Meeting|Host|Organizer|Participants|Attendees|Location|Agenda|Topic|Topics|Duration|Channel|Source)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_HEADING_PREFIX_RE = re.compile(r"^\s*#{1,6}\s+(.+)$")
_UNDERLINE_RE = re.compile(r"^\s*[=\-_]{3,}\s*$")
_TITLE_MINOR_WORDS = {
    "a", "an", "and", "as", "at", "by", "for", "from", "in",
    "of", "on", "or", "the", "to", "vs", "with", "&", "-", "–", "—", "|", "/",
}
_IGNORED_VALUE_TOKENS = {"unknown", "none", "n/a", "na", "tbd", "unassigned", ""}
NON_PARTICIPANT_LABELS = {
    "date", "time", "title", "meeting", "meeting title", "meeting date",
    "meeting time", "meeting host", "meeting participants", "host", "organizer",
    "participant", "participants", "attendee", "attendees", "location", "agenda",
    "topic", "topics", "duration", "channel", "source", "guest", "speaker",
    "moderator", "facilitator", "unknown", "none", "n/a", "na", "tbd", "unassigned",
}
_NON_SPEAKER_SINGLE_WORDS = {
    "agreed", "alright", "anyway", "approved", "blocked", "bye", "cheers",
    "completed", "confirmed", "congrats", "continued", "correct", "definitely",
    "done", "everyone", "exactly", "false", "finally", "fine", "goodbye",
    "great", "hello", "here", "hey", "hi", "intro", "introduction", "later",
    "maybe", "morning", "afternoon", "evening", "next", "no", "none", "nope",
    "noted", "now", "ok", "okay", "pending", "please", "question", "questions",
    "ready", "rejected", "right", "sorry", "soon", "started", "status", "sure",
    "team", "tentative", "thank", "thanks", "there", "true", "unassigned",
    "unknown", "unresolved", "welcome", "well", "yeah", "yep", "yes",
}
_TITLE_OR_SECTION_WORDS = {
    "action", "actions", "agenda", "annual", "appendix", "assessment", "budget",
    "business", "call", "chapter", "chapters", "checklist", "closing", "customer",
    "daily", "dashboard", "database", "date", "dates", "demo", "deployment",
    "details", "discussion", "discussions", "draft", "engineering", "experience",
    "feature", "feedback", "finding", "findings", "follow", "followup", "general",
    "goals", "highlights", "improvement", "improvements", "integration",
    "interview", "interviews", "issue", "issues", "item", "items", "key",
    "kickoff", "launch", "marketing", "meeting", "meetings", "migration",
    "minutes", "monthly", "note", "notes", "onboarding", "overview", "part",
    "parts", "performance", "phase", "plan", "planning", "plans", "platform",
    "point", "points", "product", "progress", "project", "quarterly", "recap",
    "readiness", "release", "report", "reports", "retrospective", "review",
    "reviews", "risk", "risks", "roadmap", "sales", "schedule", "section",
    "session", "sprint", "standup", "step", "steps", "strategy", "summary",
    "summaries", "support", "sync", "takeaway", "takeaways", "task", "tasks",
    "timeline", "topic", "topics", "transcript", "update", "updates", "weekly",
    "workflow", "workshop",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
}
_NON_SPEAKER_PHRASES = {
    "good morning", "good afternoon", "good evening", "thank you", "sounds good",
    "welcome everyone", "meeting adjourned", "next steps", "action items",
    "key points", "key takeaways",
}
_HONORIFIC_WORDS = {"dr.", "mr.", "mrs.", "ms.", "prof."}
_NAME_PARTICLES = {"de", "del", "la", "van", "von", "da", "dos"}
_NAME_SUBWORD_SPLIT_RE = re.compile(r"([-'])")


def _normalize_name_word(word: str) -> str:
    parts = _NAME_SUBWORD_SPLIT_RE.split(word)
    out: list[str] = []
    for part in parts:
        if not part or part in {"-", "'"}:
            out.append(part)
            continue
        has_upper = any(ch.isupper() for ch in part)
        has_lower = any(ch.islower() for ch in part)
        if has_upper and has_lower and part[0].isupper():
            out.append(part)
        else:
            out.append(part[0].upper() + part[1:].lower())
    return "".join(out)


def normalize_participant_name(raw: str | None, *, exclude_non_participants: bool = True) -> str | None:
    """Trim/collapse whitespace, normalize capitalization, and exclude metadata labels."""
    if not raw:
        return None
    collapsed = " ".join(raw.strip().split())
    if not collapsed:
        return None
    if exclude_non_participants and collapsed.lower() in NON_PARTICIPANT_LABELS:
        return None

    normalized = " ".join(_normalize_name_word(word) for word in collapsed.split(" "))
    if exclude_non_participants and normalized.lower() in NON_PARTICIPANT_LABELS:
        return None
    return normalized


class TranscriptValidationError(ValueError):
    """Raised when an uploaded or pasted transcript fails validation."""


@dataclass(frozen=True)
class TranscriptMetadata:
    host_name: str | None
    participants: list[str]


@dataclass(frozen=True)
class ParsedCue:
    speaker_label: str
    start_ms: int
    end_ms: int
    text: str
    position: int


def _clean_metadata_name(raw: str) -> str | None:
    cleaned = " ".join(raw.strip().split())
    if not cleaned or cleaned.lower() in _IGNORED_VALUE_TOKENS:
        return None
    return normalize_participant_name(cleaned)


def extract_transcript_metadata(raw_text: str, transcript_format: str) -> TranscriptMetadata:
    """Extract optional Host and Participants header metadata from plaintext or VTT transcripts."""
    if not raw_text or not raw_text.strip():
        return TranscriptMetadata(host_name=None, participants=[])

    fmt = transcript_format.strip().lower()
    if fmt == "json":
        return TranscriptMetadata(host_name=None, participants=[])

    cleaned = raw_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in cleaned.split("\n") if line.strip()]

    host_name: str | None = None
    participants: list[str] = []
    seen_participants: set[str] = set()

    for line in lines:
        if fmt == "vtt":
            if "-->" in line:
                break
            if line.upper().startswith("WEBVTT"):
                continue
            if line.upper().startswith("NOTE"):
                line = line[4:].strip()
                if not line:
                    continue

        match = _METADATA_LINE_RE.match(line)
        if not match:
            continue

        key = match.group(1).strip().lower()
        val = match.group(2).strip()
        if key in {"host", "organizer"} and host_name is None:
            host_name = _clean_metadata_name(val)
        elif key in {"participants", "attendees"}:
            for part in re.split(r"[,;]+", val):
                person = _clean_metadata_name(part)
                if person and person.lower() not in seen_participants:
                    seen_participants.add(person.lower())
                    participants.append(person)

    return TranscriptMetadata(host_name=host_name, participants=participants)


def infer_format_from_filename(filename: str | None, declared_format: str | None = None) -> str:
    """Validate file extension and optional declared format agreement."""
    if not filename or "." not in filename:
        raise TranscriptValidationError("Upload a .txt, .vtt, or .json transcript.")

    ext = "." + filename.rsplit(".", 1)[-1].lower()
    inferred = ALLOWED_EXTENSIONS.get(ext)
    if inferred is None:
        raise TranscriptValidationError("Upload a .txt, .vtt, or .json transcript.")

    if declared_format is not None and declared_format.strip():
        normalized = declared_format.strip().lower()
        if normalized not in VALID_FORMATS or normalized != inferred:
            raise TranscriptValidationError("The file extension does not match the transcript format.")

    return inferred


def _parse_vtt_timestamp(raw: str, cue_index: int) -> int:
    match = _VTT_TIMESTAMP_RE.match(raw.strip())
    if not match:
        raise TranscriptValidationError(f'Cue {cue_index} has an invalid timestamp "{raw.strip()}".')

    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int(match.group(4))
    return ((hours * 3600) + (minutes * 60) + seconds) * 1000 + millis


def _parse_plaintext_timestamp(raw: str) -> int | None:
    parts = raw.replace(",", ".").strip().split(":")
    if len(parts) == 2:
        hours = 0
        minutes_str, sec_str = parts
    elif len(parts) == 3:
        hours_str, minutes_str, sec_str = parts
        hours = int(hours_str)
    else:
        return None

    minutes = int(minutes_str)
    if "." in sec_str:
        sec_part, ms_part = sec_str.split(".", 1)
        seconds = int(sec_part)
        millis = int(ms_part.ljust(3, "0")[:3])
    else:
        seconds = int(sec_str)
        millis = 0

    if minutes >= 60 or seconds >= 60:
        return None

    return ((hours * 3600) + (minutes * 60) + seconds) * 1000 + millis


def _clean_speaker_label(raw: str) -> str:
    collapsed = " ".join(raw.strip().split())
    stripped = _ROLE_TAG_RE.sub("", collapsed).strip()
    return stripped or "Speaker"


def _extract_speaker_and_text(raw_text: str) -> tuple[str, str]:
    text = raw_text.strip()
    if not text:
        return "Speaker", ""

    match = _SPEAKER_PREFIX_RE.match(text)
    if match:
        candidate = match.group(1).strip()
        body = match.group(2).strip()
        if candidate.lower() not in {"http", "https"} and body:
            return _clean_speaker_label(candidate), body

    return "Speaker", text


def _extract_standalone_speaker_name(raw: str) -> str | None:
    """Return a cleaned speaker name only when a header line clearly represents a person, not prose or a title."""
    collapsed = " ".join(raw.strip().split())
    if not collapsed or len(collapsed) > 60:
        return None
    if collapsed.endswith((".", "?", "!", ",", ";", ":", "—", "–")):
        return None

    without_role = _ROLE_TAG_RE.sub("", collapsed).strip()
    if not without_role or "(" in without_role or ")" in without_role:
        return None
    if any(ch.isdigit() for ch in without_role):
        return None

    lowered = without_role.lower()
    if lowered in NON_PARTICIPANT_LABELS or lowered in _NON_SPEAKER_SINGLE_WORDS or lowered in _NON_SPEAKER_PHRASES:
        return None

    words = without_role.split(" ")
    if not (1 <= len(words) <= 4):
        return None

    if len(words) == 1 and words[0].lower() in _TITLE_OR_SECTION_WORDS:
        return None
    if len(words) >= 2 and any(w.strip(".'’-").lower() in _TITLE_OR_SECTION_WORDS for w in words):
        return None

    for idx, word in enumerate(words):
        if idx == 0 and len(words) >= 2 and word.lower() in _HONORIFIC_WORDS:
            continue
        if 0 < idx < len(words) - 1 and len(words) >= 3 and word.lower() in _NAME_PARTICLES:
            continue
        if not re.match(r"^[A-Z][A-Za-z'’.-]*$", word):
            return None
        if len(word) >= 4 and word.isupper():
            return None

    return without_role


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _parse_json_cues(raw_text: str) -> list[tuple[str, int, int, str]]:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise TranscriptValidationError("JSON transcript must be a list of cues with text.") from exc

    if not isinstance(payload, list):
        raise TranscriptValidationError("JSON transcript must be a list of cues with text.")

    if len(payload) == 0:
        raise TranscriptValidationError("Transcript is empty.")

    cues: list[tuple[str, int, int, str]] = []
    for idx, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise TranscriptValidationError("JSON transcript must be a list of cues with text.")

        text_val = item.get("text")
        if not isinstance(text_val, str) or not text_val.strip():
            raise TranscriptValidationError("JSON transcript must be a list of cues with text.")

        if "start_ms" in item or "end_ms" in item:
            raw_start = item.get("start_ms")
            raw_end = item.get("end_ms")
            if not (_is_finite_number(raw_start) and _is_finite_number(raw_end)):
                raise TranscriptValidationError(f"Cue {idx} has an invalid time range.")
            start_ms = round(float(raw_start))
            end_ms = round(float(raw_end))
        elif "start" in item or "end" in item:
            raw_start = item.get("start")
            raw_end = item.get("end")
            if not (_is_finite_number(raw_start) and _is_finite_number(raw_end)):
                raise TranscriptValidationError(f"Cue {idx} has an invalid time range.")
            start_ms = round(float(raw_start) * 1000)
            end_ms = round(float(raw_end) * 1000)
        else:
            raise TranscriptValidationError(f"Cue {idx} has an invalid time range.")

        if start_ms < 0 or end_ms <= start_ms:
            raise TranscriptValidationError(f"Cue {idx} has an invalid time range.")

        raw_speaker = item.get("speaker") or item.get("speaker_label") or item.get("name")
        speaker = _clean_speaker_label(raw_speaker) if isinstance(raw_speaker, str) and raw_speaker.strip() else "Speaker"
        cues.append((speaker, start_ms, end_ms, text_val.strip()))

    return cues


def _parse_vtt_cues(raw_text: str) -> list[tuple[str, int, int, str]]:
    cleaned = raw_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = cleaned.split("\n")
    first_non_empty = next((line.strip() for line in lines if line.strip()), "")
    if not first_non_empty.startswith("WEBVTT"):
        raise TranscriptValidationError("VTT transcript has no cues.")

    blocks = re.split(r"\n\s*\n", cleaned.strip())
    cues: list[tuple[str, int, int, str]] = []
    cue_counter = 0

    for block_idx, block in enumerate(blocks):
        block_lines = [line.rstrip() for line in block.split("\n") if line.strip()]
        if not block_lines:
            continue

        head = block_lines[0].strip()
        if block_idx == 0 and head.startswith("WEBVTT"):
            if "-->" not in block:
                continue
        if head.startswith(("NOTE", "STYLE", "REGION")):
            continue

        timing_idx = next((i for i, line in enumerate(block_lines) if "-->" in line), None)
        if timing_idx is None:
            continue

        cue_counter += 1
        timing_line = block_lines[timing_idx]
        left, right = timing_line.split("-->", 1)
        start_raw = left.strip()
        right_parts = right.strip().split()
        end_raw = right_parts[0] if right_parts else ""

        start_ms = _parse_vtt_timestamp(start_raw, cue_counter)
        end_ms = _parse_vtt_timestamp(end_raw, cue_counter)
        if end_ms <= start_ms:
            raise TranscriptValidationError(f"Cue {cue_counter} ends before it starts.")

        cue_lines = [line.strip() for line in block_lines[timing_idx + 1 :] if line.strip()]
        if not cue_lines:
            continue

        raw_cue_text = " ".join(cue_lines).strip()
        voice_match = _VTT_VOICE_RE.match(raw_cue_text)
        if voice_match:
            speaker = _clean_speaker_label(voice_match.group(1))
            text = _VTT_TAG_RE.sub("", voice_match.group(2)).strip()
        else:
            first_plain = _VTT_TAG_RE.sub("", cue_lines[0]).strip()
            standalone_spk = (
                _extract_standalone_speaker_name(first_plain)
                if len(cue_lines) >= 2 and ":" not in first_plain
                else None
            )
            if standalone_spk and _extract_standalone_speaker_name(_VTT_TAG_RE.sub("", cue_lines[1]).strip()) is None:
                speaker = standalone_spk
                text = " ".join(_VTT_TAG_RE.sub("", line).strip() for line in cue_lines[1:]).strip()
            else:
                stripped_tags = _VTT_TAG_RE.sub("", raw_cue_text).strip()
                speaker, text = _extract_speaker_and_text(stripped_tags)

        if text:
            cues.append((speaker, start_ms, end_ms, text))

    if not cues:
        raise TranscriptValidationError("VTT transcript has no cues.")

    return cues


def _normalize_title_text(raw: str | None) -> str:
    if not raw:
        return ""
    stripped = _HEADING_PREFIX_RE.sub(r"\1", raw.strip())
    return " ".join(stripped.split()).lower()


def _is_standalone_title_line(line: str, *, meeting_title: str | None = None) -> bool:
    """Return True when an unlabeled leading line is a standalone document/meeting title rather than dialogue."""
    cleaned = line.strip()
    if not cleaned:
        return False
    if _HEADING_PREFIX_RE.match(cleaned) or _UNDERLINE_RE.match(cleaned):
        return True

    norm_line = _normalize_title_text(cleaned)
    norm_meeting = _normalize_title_text(meeting_title)
    if norm_meeting and norm_line == norm_meeting:
        return True

    if cleaned.endswith((".", "?", "!", ",", ";", ":")):
        return False
    words = cleaned.split()
    if len(words) < 2 or len(words) > 12 or len(cleaned) > 100:
        return False

    capitalized_count = 0
    for word in words:
        token = word.strip("()[]{}\"'`.,;:-–—")
        if not token:
            continue
        if token.lower() in _TITLE_MINOR_WORDS:
            continue
        first_ch = token[0]
        if first_ch.isupper() or first_ch.isdigit():
            capitalized_count += 1
        else:
            return False

    return capitalized_count >= 2


def _parse_srt_timing_line(line: str) -> tuple[int, int] | None:
    match = _SRT_TIMING_RE.match(line)
    if not match:
        return None
    start_ms = _parse_plaintext_timestamp(match.group(1))
    end_ms = _parse_plaintext_timestamp(match.group(2))
    if start_ms is None or end_ms is None or end_ms <= start_ms:
        return None
    return start_ms, end_ms


def _is_explicit_cue_line(line: str, *, meeting_title: str | None = None) -> bool:
    if not line or _METADATA_LINE_RE.match(line) or _HEADING_PREFIX_RE.match(line) or _UNDERLINE_RE.match(line):
        return True
    norm_meeting = _normalize_title_text(meeting_title)
    if norm_meeting and _normalize_title_text(line) == norm_meeting:
        return True
    if _parse_srt_timing_line(line) is not None:
        return True
    speaker_ts = _SPEAKER_WITH_TS_RE.match(line)
    if speaker_ts and _parse_plaintext_timestamp(speaker_ts.group(2)) is not None:
        return True
    ts_match = _LEADING_TS_RE.match(line)
    if ts_match and _parse_plaintext_timestamp(ts_match.group(1)) is not None:
        return True
    speaker_match = _SPEAKER_PREFIX_RE.match(line)
    if speaker_match:
        candidate = speaker_match.group(1).strip()
        body = speaker_match.group(2).strip()
        if candidate.lower() not in {"http", "https"} and body:
            return True
    return False


def _has_following_unlabeled_dialogue(
    raw_lines: list[str],
    idx: int,
    *,
    meeting_title: str | None = None,
) -> bool:
    if idx + 1 >= len(raw_lines):
        return False
    nxt = raw_lines[idx + 1]
    if _is_explicit_cue_line(nxt, meeting_title=meeting_title):
        return False
    if _extract_standalone_speaker_name(nxt) is not None:
        return False
    return True


def _is_dialogue_line(
    raw_lines: list[str],
    idx: int,
    *,
    meeting_title: str | None = None,
) -> bool:
    """Return True when a plaintext line carries an explicit speaker, timestamp, or standalone speaker block."""
    line = raw_lines[idx]
    if not line or _METADATA_LINE_RE.match(line) or _HEADING_PREFIX_RE.match(line) or _UNDERLINE_RE.match(line):
        return False
    norm_meeting = _normalize_title_text(meeting_title)
    if norm_meeting and _normalize_title_text(line) == norm_meeting:
        return False

    if _parse_srt_timing_line(line) is not None:
        return True

    speaker_ts = _SPEAKER_WITH_TS_RE.match(line)
    if speaker_ts and _parse_plaintext_timestamp(speaker_ts.group(2)) is not None:
        return True

    ts_match = _LEADING_TS_RE.match(line)
    if ts_match and _parse_plaintext_timestamp(ts_match.group(1)) is not None:
        if ts_match.group(2).strip() or idx + 1 < len(raw_lines):
            return True

    speaker_match = _SPEAKER_PREFIX_RE.match(line)
    if speaker_match:
        candidate = speaker_match.group(1).strip()
        body = speaker_match.group(2).strip()
        if candidate.lower() not in {"http", "https"} and body:
            return True

    if _extract_standalone_speaker_name(line) is not None and _has_following_unlabeled_dialogue(
        raw_lines, idx, meeting_title=meeting_title
    ):
        return True

    return False


def _parse_plaintext_cues(raw_text: str, *, meeting_title: str | None = None) -> list[tuple[str, int, int, str]]:
    cleaned = raw_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = [line.strip() for line in cleaned.split("\n") if line.strip()]
    if not raw_lines:
        raise TranscriptValidationError("Transcript is empty.")

    has_srt_timings = any(_parse_srt_timing_line(line) is not None for line in raw_lines)
    if has_srt_timings and raw_lines[0].upper().startswith("WEBVTT"):
        raw_lines = raw_lines[1:]
        if not raw_lines:
            raise TranscriptValidationError("Transcript is empty.")

    first_dialogue_idx = next(
        (idx for idx in range(len(raw_lines)) if _is_dialogue_line(raw_lines, idx, meeting_title=meeting_title)),
        None,
    )
    if first_dialogue_idx is None:
        raise TranscriptValidationError("Transcript is empty.")

    # Non-dialogue lines preceding explicit header metadata (Date:, Host:, Participants:, etc.)
    # belong to the document title/header block rather than spoken transcript turns.
    last_header_meta_idx = -1
    for idx in range(first_dialogue_idx):
        line = raw_lines[idx]
        if _METADATA_LINE_RE.match(line) or _HEADING_PREFIX_RE.match(line) or _UNDERLINE_RE.match(line):
            last_header_meta_idx = idx

    parsed_entries: list[tuple[str, int | None, int | None, str]] = []
    structured_count = 0
    pending_timing: tuple[int, int | None] | None = None

    for idx, line in enumerate(raw_lines):
        if _METADATA_LINE_RE.match(line) or _HEADING_PREFIX_RE.match(line) or _UNDERLINE_RE.match(line):
            continue
        if has_srt_timings and line.isdigit() and idx + 1 < len(raw_lines) and _parse_srt_timing_line(raw_lines[idx + 1]) is not None:
            continue

        if idx < first_dialogue_idx:
            if idx <= last_header_meta_idx:
                continue
            if _is_standalone_title_line(line, meeting_title=meeting_title):
                continue
            parsed_entries.append(("Speaker", None, None, line))
            continue

        srt_timing = _parse_srt_timing_line(line)
        if srt_timing is not None:
            pending_timing = srt_timing
            continue

        speaker_ts_match = _SPEAKER_WITH_TS_RE.match(line)
        if speaker_ts_match:
            ts_ms = _parse_plaintext_timestamp(speaker_ts_match.group(2))
            if ts_ms is not None:
                pending_timing = None
                structured_count += 1
                parsed_entries.append(
                    (_clean_speaker_label(speaker_ts_match.group(1)), ts_ms, None, speaker_ts_match.group(3).strip())
                )
                continue

        ts_match = _LEADING_TS_RE.match(line)
        if ts_match:
            ts_ms = _parse_plaintext_timestamp(ts_match.group(1))
            if ts_ms is not None:
                rest = ts_match.group(2).strip()
                if not rest:
                    pending_timing = (ts_ms, None)
                    continue

                pending_timing = None
                speaker, body = _extract_speaker_and_text(rest)
                if speaker != "Speaker":
                    structured_count += 1
                    parsed_entries.append((speaker, ts_ms, None, body))
                    continue

                standalone_spk = _extract_standalone_speaker_name(rest)
                if standalone_spk is not None and _has_following_unlabeled_dialogue(
                    raw_lines, idx, meeting_title=meeting_title
                ):
                    structured_count += 1
                    parsed_entries.append((standalone_spk, ts_ms, None, ""))
                    continue

                if body:
                    structured_count += 1
                    parsed_entries.append(("Speaker", ts_ms, None, body))
                    continue

        if pending_timing is not None:
            p_start, p_end = pending_timing
            voice_match = _VTT_VOICE_RE.match(line)
            if voice_match:
                voice_body = _VTT_TAG_RE.sub("", voice_match.group(2)).strip()
                if voice_body:
                    pending_timing = None
                    structured_count += 1
                    parsed_entries.append((_clean_speaker_label(voice_match.group(1)), p_start, p_end, voice_body))
                    continue

        speaker_match = _SPEAKER_PREFIX_RE.match(line)
        if speaker_match:
            candidate = speaker_match.group(1).strip()
            body = speaker_match.group(2).strip()
            if _METADATA_LINE_RE.match(line):
                continue
            if candidate.lower() not in {"http", "https"} and body:
                p_start, p_end = pending_timing if pending_timing is not None else (None, None)
                pending_timing = None
                structured_count += 1
                parsed_entries.append((_clean_speaker_label(candidate), p_start, p_end, body))
                continue

        standalone_spk = _extract_standalone_speaker_name(line)
        if standalone_spk is not None and _has_following_unlabeled_dialogue(
            raw_lines, idx, meeting_title=meeting_title
        ):
            p_start, p_end = pending_timing if pending_timing is not None else (None, None)
            pending_timing = None
            structured_count += 1
            parsed_entries.append((standalone_spk, p_start, p_end, ""))
            continue

        if pending_timing is not None:
            p_start, p_end = pending_timing
            pending_timing = None
            structured_count += 1
            parsed_entries.append(("Speaker", p_start, p_end, _VTT_TAG_RE.sub("", line).strip()))
            continue

        if parsed_entries:
            prev_speaker, prev_ts, prev_end, prev_text = parsed_entries[-1]
            joined = f"{prev_text} {line}".strip() if prev_text else line
            parsed_entries[-1] = (prev_speaker, prev_ts, prev_end, joined)
        else:
            parsed_entries.append(("Speaker", None, None, line))

    parsed_entries = [(s, st, en, t) for s, st, en, t in parsed_entries if t.strip()]
    if structured_count == 0 or not parsed_entries:
        raise TranscriptValidationError("Transcript is empty.")

    has_any_timestamp = any(ts is not None for _, ts, _, _ in parsed_entries)
    cues: list[tuple[str, int, int, str]] = []

    if not has_any_timestamp:
        for idx, (speaker, _, _, text) in enumerate(parsed_entries):
            start_ms = idx * 8000
            cues.append((speaker, start_ms, start_ms + 8000, text))
    else:
        stamped_entries: list[tuple[str, int, int | None, str]] = []
        last_ts = 0
        for idx, (speaker, ts, explicit_end, text) in enumerate(parsed_entries):
            effective_ts = ts if ts is not None else (0 if idx == 0 else last_ts + 8000)
            last_ts = effective_ts
            stamped_entries.append((speaker, effective_ts, explicit_end, text))

        for idx, (speaker, start_ms, explicit_end, text) in enumerate(stamped_entries):
            if explicit_end is not None and explicit_end > start_ms:
                end_ms = explicit_end
            elif idx + 1 < len(stamped_entries):
                next_start = stamped_entries[idx + 1][1]
                end_ms = next_start if next_start > start_ms else start_ms + 8000
            else:
                end_ms = start_ms + 8000
            cues.append((speaker, start_ms, end_ms, text))

    return cues


def parse_transcript(
    raw_text: str,
    transcript_format: str,
    *,
    raw_byte_size: int | None = None,
    meeting_title: str | None = None,
) -> list[ParsedCue]:
    """Validate and parse plaintext, WebVTT, or JSON transcripts into sorted non-overlapping cues."""
    byte_len = raw_byte_size if raw_byte_size is not None else len(raw_text.encode("utf-8"))
    if byte_len > MAX_TRANSCRIPT_BYTES:
        raise TranscriptValidationError("This transcript is larger than 2 MB.")

    if not raw_text or not raw_text.strip():
        raise TranscriptValidationError("Transcript is empty.")

    fmt = transcript_format.strip().lower()
    if fmt not in VALID_FORMATS:
        raise TranscriptValidationError("Upload a .txt, .vtt, or .json transcript.")

    if fmt == "json":
        raw_cues = _parse_json_cues(raw_text)
    elif fmt == "vtt":
        raw_cues = _parse_vtt_cues(raw_text)
    else:
        raw_cues = _parse_plaintext_cues(raw_text, meeting_title=meeting_title)

    indexed = [(start_ms, idx, speaker, end_ms, text) for idx, (speaker, start_ms, end_ms, text) in enumerate(raw_cues)]
    indexed.sort(key=lambda item: (item[0], item[1]))

    result: list[ParsedCue] = []
    for pos, (start_ms, _orig_idx, speaker, end_ms, text) in enumerate(indexed):
        if pos > 0 and start_ms < result[pos - 1].end_ms:
            raise TranscriptValidationError(f"Cue {pos + 1} overlaps the previous cue.")
        result.append(
            ParsedCue(
                speaker_label=speaker.strip() or "Speaker",
                start_ms=start_ms,
                end_ms=end_ms,
                text=text.strip(),
                position=pos,
            )
        )

    return result
