from collections import Counter
from dataclasses import dataclass
import re

from app.models.meeting import TranscriptSegment
from app.utils.colors import normalize_topic

_STOPWORDS = {
    "about", "above", "after", "again", "against", "also", "another", "around",
    "because", "been", "before", "being", "below", "between", "both", "could",
    "doing", "down", "during", "each", "either", "enough", "every", "first",
    "from", "further", "going", "good", "great", "have", "having", "here",
    "hers", "herself", "himself", "into", "just", "know", "like", "make",
    "many", "maybe", "more", "most", "much", "must", "myself", "need", "never",
    "next", "only", "other", "ours", "ourselves", "over", "really", "right",
    "said", "same", "should", "some", "someone", "something", "still", "such",
    "sure", "take", "than", "that", "their", "theirs", "them", "themselves",
    "then", "there", "these", "they", "thing", "think", "this", "those",
    "through", "time", "today", "under", "until", "very", "want", "well",
    "were", "what", "when", "where", "which", "while", "will", "with", "would",
    "yeah", "your", "yours", "yourself",
}

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"\b[a-z]{4,}\b")

_PERSONAL_ACTION_PATTERNS = (
    re.compile(r"\bi will\b", re.IGNORECASE),
    re.compile(r"\bi'll\b", re.IGNORECASE),
    re.compile(r"\bi am going to\b", re.IGNORECASE),
    re.compile(r"\bi'm going to\b", re.IGNORECASE),
)

_TEAM_ACTION_PATTERNS = (
    re.compile(r"\blet's\b", re.IGNORECASE),
    re.compile(r"\blet us\b", re.IGNORECASE),
    re.compile(r"\bwe should\b", re.IGNORECASE),
    re.compile(r"\bneed to\b", re.IGNORECASE),
    re.compile(r"\bfollow up\b", re.IGNORECASE),
    re.compile(r"\baction item\b", re.IGNORECASE),
)


@dataclass(frozen=True)
class BuiltChapter:
    title: str
    start_ms: int
    body: str
    position: int


@dataclass(frozen=True)
class BuiltActionItem:
    text: str
    assignee_id: int | None
    assignee_label: str | None
    position: int


@dataclass(frozen=True)
class ExtractiveNotes:
    overview: str
    notes: str
    key_points: list[str]
    chapters: list[BuiltChapter]
    topics: list[str]
    action_items: list[BuiltActionItem]


def _first_sentence(text: str) -> str:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return ""
    parts = _SENTENCE_SPLIT_RE.split(cleaned, maxsplit=1)
    sentence = parts[0].strip()
    if sentence and sentence[-1] not in ".!?":
        sentence += "."
    return sentence


def _truncate(text: str, limit: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    cutoff = cleaned[: limit - 3].rsplit(" ", 1)[0]
    return (cutoff or cleaned[: limit - 3]).rstrip() + "..."


def _build_overview(segments: list[TranscriptSegment]) -> str:
    sentences = [_first_sentence(seg.text) for seg in segments[:4] if seg.text.strip()]
    joined = " ".join(s for s in sentences if s)
    return _truncate(joined or "Transcript imported.", 600)


def _build_key_points(segments: list[TranscriptSegment]) -> list[str]:
    if not segments:
        return []

    total = len(segments)
    target = min(5, total)
    if target == total:
        indices = list(range(total))
    else:
        step = total / target
        indices = [min(total - 1, int(i * step)) for i in range(target)]

    points: list[str] = []
    seen: set[str] = set()
    for idx in indices:
        sentence = _first_sentence(segments[idx].text)
        if sentence and sentence.lower() not in seen:
            seen.add(sentence.lower())
            points.append(_truncate(sentence, 220))
    return points


def _build_notes(segments: list[TranscriptSegment], topics: list[str]) -> str:
    speakers: list[str] = []
    seen_speakers: set[str] = set()
    for seg in segments:
        label = seg.speaker_label.strip() or "Speaker"
        if label.lower() not in seen_speakers:
            seen_speakers.add(label.lower())
            speakers.append(label)

    speaker_summary = ", ".join(speakers[:5]) if speakers else "participants"
    topic_summary = ", ".join(t.title() for t in topics[:4]) if topics else "general discussion"

    excerpts = [_first_sentence(seg.text) for seg in segments[:6] if seg.text.strip()]
    body = (
        f"Extracted automatically from the transcript ({len(segments)} turns involving {speaker_summary}). "
        f"Primary themes: {topic_summary}. "
        + " ".join(excerpts)
    )
    return _truncate(body, 800)


def _build_chapters(segments: list[TranscriptSegment]) -> list[BuiltChapter]:
    if not segments:
        return []

    total_ms = segments[-1].end_ms
    use_time_buckets = total_ms >= 600_000 and len(segments) > 16

    buckets: list[list[TranscriptSegment]] = []
    if use_time_buckets:
        current_bucket: list[TranscriptSegment] = []
        bucket_end_ms = 300_000
        for seg in segments:
            if current_bucket and seg.start_ms >= bucket_end_ms:
                buckets.append(current_bucket)
                current_bucket = [seg]
                while seg.start_ms >= bucket_end_ms:
                    bucket_end_ms += 300_000
            else:
                current_bucket.append(seg)
        if current_bucket:
            buckets.append(current_bucket)
    else:
        for i in range(0, len(segments), 8):
            buckets.append(segments[i : i + 8])

    chapters: list[BuiltChapter] = []
    for pos, bucket in enumerate(buckets):
        first_line = " ".join(bucket[0].text.strip().split())
        words = first_line.split()[:6]
        title = " ".join(words).rstrip(".,!?:;") or f"Section {pos + 1}"
        if len(first_line.split()) > 6:
            title += "..."
        body_text = " ".join(seg.text.strip() for seg in bucket if seg.text.strip())
        chapters.append(
            BuiltChapter(
                title=_truncate(title, 120),
                start_ms=bucket[0].start_ms,
                body=_truncate(body_text, 280),
                position=pos,
            )
        )
    return chapters


def _build_topics(segments: list[TranscriptSegment]) -> list[str]:
    counts: Counter[str] = Counter()
    for seg in segments:
        for token in _WORD_RE.findall(seg.text.lower()):
            if token not in _STOPWORDS:
                counts[token] += 1

    topics: list[str] = []
    seen: set[str] = set()
    for token, _ in counts.most_common(12):
        norm = normalize_topic(token)
        if norm and norm not in seen:
            seen.add(norm)
            topics.append(norm)
        if len(topics) == 6:
            break
    return topics


def _build_action_items(segments: list[TranscriptSegment]) -> list[BuiltActionItem]:
    items: list[BuiltActionItem] = []
    seen_texts: set[str] = set()

    for seg in segments:
        cleaned = " ".join(seg.text.strip().split())
        if not cleaned:
            continue

        is_personal = any(p.search(cleaned) for p in _PERSONAL_ACTION_PATTERNS)
        is_team = any(p.search(cleaned) for p in _TEAM_ACTION_PATTERNS)
        if not (is_personal or is_team):
            continue

        item_text = _truncate(cleaned, 240)
        if item_text.lower() in seen_texts:
            continue
        seen_texts.add(item_text.lower())

        if is_personal:
            assignee_id = seg.speaker_id
            assignee_label = seg.speaker_label
        else:
            assignee_id = None
            assignee_label = None

        items.append(
            BuiltActionItem(
                text=item_text,
                assignee_id=assignee_id,
                assignee_label=assignee_label,
                position=len(items),
            )
        )
        if len(items) == 6:
            break

    return items


def build_extractive_notes(segments: list[TranscriptSegment]) -> ExtractiveNotes:
    """Deterministically extract overview, key points, notes, chapters, topics, and action items."""
    ordered = sorted(segments, key=lambda s: s.position)
    topics = _build_topics(ordered)
    return ExtractiveNotes(
        overview=_build_overview(ordered),
        notes=_build_notes(ordered, topics),
        key_points=_build_key_points(ordered),
        chapters=_build_chapters(ordered),
        topics=topics,
        action_items=_build_action_items(ordered),
    )
