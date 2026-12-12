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
_SPEAKER_PREFIX_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9 .,'_-]{0,60}?)\s*:\s+(.+)$")
_SPEAKER_WITH_TS_RE = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9 .,'_-]{0,60}?)\s*[\[\(]((?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)[\]\)]\s*:\s*(.+)$"
)


class TranscriptValidationError(ValueError):
    """Raised when an uploaded or pasted transcript fails validation."""


@dataclass(frozen=True)
class ParsedCue:
    speaker_label: str
    start_ms: int
    end_ms: int
    text: str
    position: int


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


def _extract_speaker_and_text(raw_text: str) -> tuple[str, str]:
    text = raw_text.strip()
    if not text:
        return "Speaker", ""

    match = _SPEAKER_PREFIX_RE.match(text)
    if match:
        candidate = match.group(1).strip()
        body = match.group(2).strip()
        if candidate.lower() not in {"http", "https"} and body:
            return candidate, body

    return "Speaker", text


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
        speaker = raw_speaker.strip() if isinstance(raw_speaker, str) and raw_speaker.strip() else "Speaker"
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

        raw_cue_text = " ".join(line.strip() for line in block_lines[timing_idx + 1 :]).strip()
        if not raw_cue_text:
            continue

        voice_match = _VTT_VOICE_RE.match(raw_cue_text)
        if voice_match:
            speaker = voice_match.group(1).strip() or "Speaker"
            text = _VTT_TAG_RE.sub("", voice_match.group(2)).strip()
        else:
            stripped_tags = _VTT_TAG_RE.sub("", raw_cue_text).strip()
            speaker, text = _extract_speaker_and_text(stripped_tags)

        if text:
            cues.append((speaker, start_ms, end_ms, text))

    if not cues:
        raise TranscriptValidationError("VTT transcript has no cues.")

    return cues


def _parse_plaintext_cues(raw_text: str) -> list[tuple[str, int, int, str]]:
    cleaned = raw_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = [line.strip() for line in cleaned.split("\n") if line.strip()]
    if not raw_lines:
        raise TranscriptValidationError("Transcript is empty.")

    parsed_entries: list[tuple[str, int | None, str]] = []
    structured_count = 0

    for line in raw_lines:
        speaker_ts_match = _SPEAKER_WITH_TS_RE.match(line)
        if speaker_ts_match:
            ts_ms = _parse_plaintext_timestamp(speaker_ts_match.group(2))
            if ts_ms is not None:
                structured_count += 1
                parsed_entries.append(
                    (speaker_ts_match.group(1).strip(), ts_ms, speaker_ts_match.group(3).strip())
                )
                continue

        ts_match = _LEADING_TS_RE.match(line)
        if ts_match:
            ts_ms = _parse_plaintext_timestamp(ts_match.group(1))
            if ts_ms is not None and ts_match.group(2).strip():
                speaker, body = _extract_speaker_and_text(ts_match.group(2))
                if body:
                    structured_count += 1
                    parsed_entries.append((speaker, ts_ms, body))
                    continue

        speaker_match = _SPEAKER_PREFIX_RE.match(line)
        if speaker_match:
            candidate = speaker_match.group(1).strip()
            body = speaker_match.group(2).strip()
            if candidate.lower() not in {"http", "https"} and body:
                structured_count += 1
                parsed_entries.append((candidate, None, body))
                continue

        if parsed_entries:
            prev_speaker, prev_ts, prev_text = parsed_entries[-1]
            parsed_entries[-1] = (prev_speaker, prev_ts, f"{prev_text} {line}")
        else:
            parsed_entries.append(("Speaker", None, line))

    if structured_count == 0 or not parsed_entries:
        raise TranscriptValidationError("Transcript is empty.")

    has_any_timestamp = any(ts is not None for _, ts, _ in parsed_entries)
    cues: list[tuple[str, int, int, str]] = []

    if not has_any_timestamp:
        for idx, (speaker, _, text) in enumerate(parsed_entries):
            start_ms = idx * 8000
            cues.append((speaker, start_ms, start_ms + 8000, text))
    else:
        stamped_entries: list[tuple[str, int, str]] = []
        last_ts = 0
        for idx, (speaker, ts, text) in enumerate(parsed_entries):
            effective_ts = ts if ts is not None else (0 if idx == 0 else last_ts + 8000)
            last_ts = effective_ts
            stamped_entries.append((speaker, effective_ts, text))

        for idx, (speaker, start_ms, text) in enumerate(stamped_entries):
            if idx + 1 < len(stamped_entries):
                next_start = stamped_entries[idx + 1][1]
                end_ms = next_start if next_start > start_ms else start_ms + 8000
            else:
                end_ms = start_ms + 8000
            cues.append((speaker, start_ms, end_ms, text))

    return cues


def parse_transcript(raw_text: str, transcript_format: str, *, raw_byte_size: int | None = None) -> list[ParsedCue]:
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
        raw_cues = _parse_plaintext_cues(raw_text)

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
