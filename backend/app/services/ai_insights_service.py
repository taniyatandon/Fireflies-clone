from dataclasses import dataclass
from datetime import datetime
import logging
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.meeting import Participant, TranscriptSegment
from app.services.llm import LLMProviderError, LLMRouter, build_default_llm_router
from app.services.notes_builder import (
    _STOPWORDS,
    BuiltActionItem,
    BuiltChapter,
    ExtractiveNotes,
    build_extractive_notes,
)
from app.utils.colors import normalize_topic

logger = logging.getLogger(__name__)

_SINGLE_PASS_CHAR_LIMIT = 28_000
_CHUNK_CHAR_LIMIT = 20_000

_WORD_TO_NUMBER: dict[str, str] = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
    "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19", "twenty": "20", "thirty": "30",
    "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70",
    "eighty": "80", "ninety": "90", "hundred": "100",
}

_MONTH_NAMES = {
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}
_WEEKDAY_NAMES = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
}

_PCT_RE = re.compile(r"\b(\d+(?:\.\d+)?)%")
_CURRENCY_RE = re.compile(r"\$\s*(\d+(?:,\d{3})*(?:\.\d+)?)")
_NUM_UNIT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|examples?|improvements?|drafts?|turns?)\b",
    re.IGNORECASE,
)
_MONTH_DAY_NUM_RE = re.compile(
    r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)
_MULTI_DIGIT_OR_DECIMAL_RE = re.compile(r"\b(\d{2,}(?:\.\d+)?|\d+\.\d+)\b")
_TWO_WORD_PROPER_RE = re.compile(r"\b([A-Z][a-z]{2,})\s+([A-Z][a-z]{2,})\b")

_SUMMARY_SYSTEM_PROMPT = """You are a precise post-meeting intelligence analyst.
Generate a grounded JSON overview and key points strictly from the provided meeting transcript.

Rules:
1. Synthesize the entire conversation in clear, professional prose—never stitch random verbatim quotes.
2. Cover the main purpose, major discussion threads, explicit facts/metrics/numbers/dates, confirmed decisions, rejected or deferred proposals, unresolved questions, risks/dependencies, and follow-ups.
3. Preserve all important numbers, percentages, metrics, and dates accurately.
4. Explicitly distinguish confirmed decisions from suggestions, proposals, and tentative/conditional targets (for example, label conditional release dates as tentative targets, not finalized decisions).
5. Do not invent participants, facts, numbers, dates, decisions, or commitments that are not in the transcript.
6. Avoid generic filler such as "In this meeting, participants gathered to discuss...". Start directly with substantive meeting context.
7. Generate 4 to 8 concise, standalone key points for substantial meetings (or 2 to 4 points for short meetings under 8 turns). Each key point must capture one meaningful point with relevant names/metrics/context and must not repeat sentences from the overview verbatim.
8. Cite exact segment position integers [pos=...] from the transcript in overview_evidence_positions and every key point's evidence_segment_positions."""

_ACTION_ITEMS_SYSTEM_PROMPT = """You are a precise post-meeting action-item extractor.
Extract ONLY genuine tasks, explicit commitments, direct assignments, and accepted follow-ups grounded strictly in the transcript.

DO NOT extract:
- Meeting introductions, agenda openers, or pleasantries (e.g. "Let's review this week's product performance", "We'll review findings before finalizing").
- Unapproved suggestions or possibilities (e.g. "We could consider caching", "We could introduce a product tour").
- Hesitant or unaccepted offers unless explicitly committed (e.g. "I might help if I have time").
- Rejected proposals (e.g. "Let's not remove verification").
- Pure observations or unanswered questions (e.g. "Dashboard takes ~5 seconds to load").

Deduplication & Ownership Rules:
1. Merge repeated mentions, assignment + acceptance pairs, and ownership confirmations of the SAME task into ONE action item. Keep the clearest imperative task wording, owner, and explicit deadline, and list all supporting segment positions in source_segment_positions.
   - Example: If Sarah assigns "Priya, please prepare three onboarding improvement suggestions by Thursday" and Priya replies "I'll review support tickets and share three suggestions by Thursday", emit ONE task for Priya Shah, NOT two.
   - Example: Do NOT emit separate items for ownership statements like "Priya owns that" or "Daniel owns the database investigation".
2. Keep genuinely distinct tasks separate even if they share the same owner or deadline (e.g. investigating email delays vs profiling database queries).
3. Resolve short confirmations like "I'll do that" or "Agreed, I'll handle it" using the immediately preceding task request and its owner/deadline.
4. Resolve first-person commitments ("I'll...", "I will...") to the segment's speaker. Resolve explicit assignments to the named participant. Never default an ambiguous/team-wide task to the meeting host or creator; set owner to null if genuinely unassigned.
5. Preserve stated deadlines verbatim in deadline_text (e.g. "Friday", "by Thursday", "next Monday", "next Tuesday", "Wednesday"). Only set due_date_iso (YYYY-MM-DD) when unambiguously grounded in the transcript/meeting date; use due_date_status="unresolved" for relative weekdays like "by Friday" or "next Monday", "tentative" for conditional/uncertain timeframes, and "confirmed" for confirmed exact dates. Set deadline_text=null if no deadline was stated.
6. Set commitment_status to "confirmed" for accepted/committed tasks, or "tentative" / "unresolved" when genuinely conditional or lacking a committed owner.
7. Quote a short verbatim snippet from the transcript in evidence_quote and cite exact [pos=...] indices in source_segment_positions."""

_TOPICS_CHAPTERS_NOTES_SYSTEM_PROMPT = """You are a precise post-meeting analyst.
Generate grounded Topics, discussion-based Chapters, and structured Notes strictly from the provided transcript.

1. TOPICS (3 to 8 concise thematic topics covering every major discussion area):
- Identify substantive discussion themes in 2 to 5 words (e.g., "Onboarding Completion Issues", "Email Verification Experience", "Dashboard Performance", "Release Planning").
- Emit 3 to 8 distinct themes when the meeting covers multiple subjects; merge synonymous or closely related subtopics rather than emitting duplicates or one topic per individual action item.
- NEVER output generic single words or action verbs (forbidden examples: "Prepare", "Improve", "Discussion", "Meeting", "Findings", "Review", "Responsible", "Report", "Updates", "Questions").
- Cite actual [pos=...] indices in evidence_segment_positions.

2. CHAPTERS (discussion-based sections covering the full transcript):
- Split chapters ONLY where the conversation genuinely shifts to a new subject—never on arbitrary fixed turn counts or equal time intervals.
- Keep consecutive turns on the same subject in one chapter, using exact [pos=...] bounds in strict chronological, non-overlapping order (e.g., start_segment_pos=0..end_segment_pos=4, then start_segment_pos=5..end_segment_pos=10, etc.).
- Merge closing pleasantries or 1-sentence acknowledgements (e.g., "Thanks everyone, meeting adjourned") into the preceding chapter. NEVER create a standalone chapter for adjournment/closing remarks.
- Give each chapter a concise, descriptive title (not a keyword list joined by '&') and a 1-2 sentence description summarizing what was discussed and decided in those turns. Never include turn counts or [pos=...] / segment numbers in titles or descriptions.

3. STRUCTURED NOTES (non-redundant with the overview, with these sections when grounded content exists):
- meeting_purpose: 1 concise sentence explaining the purpose and scope of the session.
- discussion_highlights: 2 to 5 concise bullets capturing key discussion context and any proposed follow-up timing (such as "Proposed reviewing progress next Tuesday") without calling a tentative follow-up "scheduled" unless a calendar time/booking was explicitly confirmed by participants.
- key_findings_and_metrics: exact numbers, percentages, metrics, latencies, or observations mentioned (empty list if none).
- decisions_made: ONLY confirmed decisions (such as explicitly keeping/rejecting a policy or explicitly approved deliverable tasks with agreed owners/deadlines). NEVER include proposed follow-up meetings ("Let's review progress next Tuesday"), unapproved suggestions, tentative offers, or deferred items here.
- open_questions_and_unresolved: unanswered questions, deferred items, tentative/conditional proposals, or suggestions explicitly not yet approved (clearly note that they remain unapproved/tentative/deferred).
- risks_and_blockers: explicit risks, user pain points, bottlenecks, or dependencies raised (empty list if none).
- Preserve all spoken names, metrics, and deadlines faithfully. Never mention transcript turn indices/counts in prose, never invent facts, and cite [pos=...] indices only in evidence_segment_positions."""


class LLMSummarySection(BaseModel):
    overview: str = Field(..., min_length=1, max_length=2500)
    discussion_highlights: list[str] = Field(default_factory=list, max_length=10)
    key_facts_and_metrics: list[str] = Field(default_factory=list, max_length=10)
    decisions_made: list[str] = Field(default_factory=list, max_length=10)
    unresolved_questions: list[str] = Field(default_factory=list, max_length=10)
    risks_and_concerns: list[str] = Field(default_factory=list, max_length=10)
    follow_ups: list[str] = Field(default_factory=list, max_length=10)
    notes: str = Field(..., min_length=1, max_length=4000)


class LLMTopicItem(BaseModel):
    topic: str = Field(..., min_length=1, max_length=80)
    subtopics: list[str] = Field(default_factory=list, max_length=8)


class LLMChapterItem(BaseModel):
    title: str = Field(..., min_length=1, max_length=140)
    start_segment_pos: int = Field(..., ge=0)
    end_segment_pos: int = Field(..., ge=0)
    summary: str = Field(..., min_length=1, max_length=400)


class LLMActionItem(BaseModel):
    text: str = Field(..., min_length=1, max_length=400)
    owner: str | None = Field(default=None, max_length=120)
    deadline_text: str | None = Field(default=None, max_length=120)
    due_date_iso: str | None = Field(default=None, max_length=32)
    due_date_status: Literal["confirmed", "tentative", "unresolved"] | None = None
    commitment_status: Literal["confirmed", "tentative", "unresolved"] = "confirmed"
    evidence_quote: str = Field(..., min_length=1, max_length=300)
    source_segment_pos: int = Field(..., ge=0)

    @field_validator("owner", "deadline_text", "due_date_iso", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class LLMInsightsPayload(BaseModel):
    """Full structured meeting intelligence schema for Phases 3-5."""

    summary: LLMSummarySection
    key_points: list[str] = Field(..., min_length=1, max_length=10)
    topics: list[LLMTopicItem] = Field(default_factory=list, max_length=8)
    chapters: list[LLMChapterItem] = Field(default_factory=list, max_length=12)
    action_items: list[LLMActionItem] = Field(default_factory=list, max_length=20)


class GroundedKeyPoint(BaseModel):
    point: str = Field(..., min_length=6, max_length=320)
    evidence_segment_positions: list[int] = Field(..., min_length=1, max_length=64)


class LLMSummaryAndKeyPointsPayload(BaseModel):
    """Phase 2 structured schema for grounded summary overview and key points."""

    overview: str = Field(..., min_length=15, max_length=2500)
    overview_evidence_positions: list[int] = Field(..., min_length=1, max_length=200)
    key_points: list[GroundedKeyPoint] = Field(..., min_length=1, max_length=8)


class LLMExtractedActionItem(BaseModel):
    """Phase 3 structured schema for a single grounded action item."""

    task: str = Field(..., min_length=4, max_length=240)
    owner: str | None = Field(default=None, max_length=120)
    deadline_text: str | None = Field(default=None, max_length=120)
    due_date_iso: str | None = Field(default=None, max_length=32)
    due_date_status: Literal["confirmed", "tentative", "unresolved"] | None = None
    commitment_status: Literal["confirmed", "tentative", "unresolved"] = "confirmed"
    evidence_quote: str = Field(..., min_length=4, max_length=300)
    source_segment_positions: list[int] = Field(..., min_length=1, max_length=6)

    @field_validator("owner", "deadline_text", "due_date_iso", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class LLMActionItemsPayload(BaseModel):
    """Phase 3 structured schema for action items extracted from a transcript."""

    action_items: list[LLMExtractedActionItem] = Field(default_factory=list, max_length=20)


class LLMTopicEntry(BaseModel):
    """Phase 4 grounded discussion theme."""

    label: str = Field(..., min_length=3, max_length=80)
    evidence_segment_positions: list[int] = Field(..., min_length=1, max_length=64)


class LLMDiscussionChapter(BaseModel):
    """Phase 4 discussion-based chapter spanning contiguous transcript segments."""

    title: str = Field(..., min_length=3, max_length=120)
    description: str = Field(..., min_length=8, max_length=320)
    start_segment_pos: int = Field(..., ge=0)
    end_segment_pos: int = Field(..., ge=0)


class LLMStructuredNotes(BaseModel):
    """Phase 4 sectioned meeting notes grounded in the transcript."""

    meeting_purpose: str | None = Field(default=None, max_length=500)
    discussion_highlights: list[str] = Field(default_factory=list, max_length=6)
    key_findings_and_metrics: list[str] = Field(default_factory=list, max_length=6)
    decisions_made: list[str] = Field(default_factory=list, max_length=6)
    open_questions_and_unresolved: list[str] = Field(default_factory=list, max_length=6)
    risks_and_blockers: list[str] = Field(default_factory=list, max_length=6)
    evidence_segment_positions: list[int] = Field(..., min_length=1, max_length=200)

    @field_validator("meeting_purpose", mode="before")
    @classmethod
    def _empty_purpose_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class LLMTopicsChaptersNotesPayload(BaseModel):
    """Phase 4 structured schema for AI topics, discussion chapters, and structured notes."""

    topics: list[LLMTopicEntry] = Field(..., min_length=1, max_length=8)
    chapters: list[LLMDiscussionChapter] = Field(..., min_length=1, max_length=12)
    notes: LLMStructuredNotes


class _LLMTopicsAndNotesSynthesisPayload(BaseModel):
    """Hierarchical consolidation schema for chunked long transcripts."""

    topics: list[LLMTopicEntry] = Field(..., min_length=1, max_length=8)
    notes: LLMStructuredNotes


@dataclass(frozen=True)
class TopicsChaptersNotesResult:
    """Phase 4 output wrapper distinguishing 'llm' from deterministic 'extractive' fallback."""

    topics: list[str]
    chapters: list[BuiltChapter]
    notes: str
    source: Literal["llm", "extractive"]


@dataclass(frozen=True)
class ActionItemsExtractionResult:
    """Phase 3 output wrapper distinguishing 'llm' from deterministic 'extractive' fallback."""

    items: list[BuiltActionItem]
    source: Literal["llm", "extractive"]


@dataclass(frozen=True)
class SummaryAndKeyPointsResult:
    """Phase 2 output wrapper distinguishing 'llm' from deterministic 'extractive' fallback."""

    overview: str
    key_points: list[str]
    source: Literal["llm", "extractive"]


@dataclass(frozen=True)
class InsightsGenerationResult:
    """Result wrapper preserving true provenance ('llm' vs deterministic 'extractive')."""

    notes: ExtractiveNotes
    source: Literal["llm", "extractive"]


def _format_ms_label(ms: int) -> str:
    total_sec = max(0, ms // 1000)
    mins, secs = divmod(total_sec, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _format_transcript_lines(segments: list[TranscriptSegment]) -> list[str]:
    return [
        f"[pos={seg.position} | {_format_ms_label(seg.start_ms)}] {seg.speaker_label}: {seg.text.strip()}"
        for seg in segments
        if seg.text.strip()
    ]


def _extract_transcript_number_tokens(
    segments: list[TranscriptSegment],
    meeting_started_at: datetime | None,
) -> set[str]:
    tokens: set[str] = set()
    for seg in segments:
        txt = seg.text
        for m in re.findall(r"\d+(?:\.\d+)?", txt):
            tokens.add(m.replace(",", ""))
        for word in re.findall(r"[a-z]+", txt.lower()):
            if word in _WORD_TO_NUMBER:
                tokens.add(_WORD_TO_NUMBER[word])
    if meeting_started_at is not None:
        tokens.add(str(meeting_started_at.year))
        tokens.add(str(meeting_started_at.day))
    return tokens


def _extract_claimed_facts_numbers(text: str) -> set[str]:
    nums: set[str] = set()
    for m in _PCT_RE.findall(text):
        nums.add(m)
    for m in _CURRENCY_RE.findall(text):
        nums.add(m.replace(",", ""))
    for m in _NUM_UNIT_RE.findall(text):
        nums.add(m)
    for m in _MONTH_DAY_NUM_RE.findall(text):
        nums.add(str(int(m)))
    for m in _MULTI_DIGIT_OR_DECIMAL_RE.findall(text):
        nums.add(m)
    return nums


def _validate_grounded_text_facts(
    text: str,
    ordered: list[TranscriptSegment],
    *,
    participants: list[Participant] | None = None,
    meeting_title: str | None = None,
    meeting_started_at: datetime | None = None,
    context_label: str = "Generated summary",
    check_proper_names: bool = True,
) -> None:
    """Ensure metrics/numbers and (for prose) two-word proper names are supported by the transcript."""
    transcript_numbers = _extract_transcript_number_tokens(ordered, meeting_started_at)
    claimed_numbers = _extract_claimed_facts_numbers(text)
    unsupported_numbers = claimed_numbers - transcript_numbers
    if unsupported_numbers:
        raise ValueError(
            f"{context_label} introduced unsupported numeric values: {sorted(unsupported_numbers)}"
        )

    if not check_proper_names:
        return

    allowed_words: set[str] = set(_MONTH_NAMES) | set(_WEEKDAY_NAMES)
    for seg in ordered:
        allowed_words.update(re.findall(r"[a-z]+", f"{seg.speaker_label} {seg.text}".lower()))
    if participants:
        for p in participants:
            allowed_words.update(re.findall(r"[a-z]+", p.name.lower()))
    if meeting_title:
        allowed_words.update(re.findall(r"[a-z]+", meeting_title.lower()))

    for first, second in _TWO_WORD_PROPER_RE.findall(text):
        if first.lower() not in allowed_words and second.lower() not in allowed_words:
            raise ValueError(f"{context_label} introduced unsupported proper name: {first} {second}")


def validate_summary_and_key_points(
    payload: LLMSummaryAndKeyPointsPayload,
    segments: list[TranscriptSegment],
    *,
    participants: list[Participant] | None = None,
    meeting_title: str | None = None,
    meeting_started_at: datetime | None = None,
) -> tuple[str, list[str]]:
    """
    Validate LLM-generated summary and key points against actual transcript evidence.
    Raises ValueError if citations, metrics/dates, or proper names are unsupported.
    """
    ordered = sorted(segments, key=lambda s: s.position)
    if not ordered:
        raise ValueError("Cannot validate summary for an empty transcript.")

    valid_positions = {seg.position for seg in ordered}

    if not payload.overview_evidence_positions or any(
        pos not in valid_positions for pos in payload.overview_evidence_positions
    ):
        raise ValueError("Overview cites non-existent transcript segment position.")

    overview = " ".join(payload.overview.strip().split())
    if len(overview) < 15:
        raise ValueError("Overview is too short to be valid.")

    cleaned_points: list[str] = []
    seen_points: set[str] = set()
    for kp in payload.key_points:
        if not kp.evidence_segment_positions or any(
            pos not in valid_positions for pos in kp.evidence_segment_positions
        ):
            raise ValueError("Key point cites non-existent transcript segment position.")

        text = " ".join(kp.point.strip().split())
        if len(text) < 6:
            continue
        lower = text.lower()
        if lower == overview.lower() or lower in seen_points:
            continue
        seen_points.add(lower)
        cleaned_points.append(text[:300])

    if not cleaned_points:
        raise ValueError("Generated output contained no valid non-empty key points.")

    combined_generated = overview + " " + " ".join(cleaned_points)
    _validate_grounded_text_facts(
        combined_generated,
        ordered,
        participants=participants,
        meeting_title=meeting_title,
        meeting_started_at=meeting_started_at,
        context_label="Generated summary",
    )

    return overview, cleaned_points[:8]


_ACTION_TOKEN_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "this", "that", "will", "share",
    "prepare", "findings", "report", "updated", "suggestions", "examples", "monday",
    "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "next",
}


def _action_similarity_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", text.lower())
        if len(tok) >= 3 and tok not in _ACTION_TOKEN_STOPWORDS
    }


def _build_meeting_owner_lookup(
    segments: list[TranscriptSegment],
    participants: list[Participant] | None,
) -> tuple[dict[str, tuple[int | None, str]], dict[str, tuple[int | None, str] | None]]:
    exact: dict[str, tuple[int | None, str]] = {}
    first_candidates: dict[str, list[tuple[int | None, str]]] = {}

    if participants:
        for p in participants:
            canon = " ".join(p.name.strip().split())
            if not canon:
                continue
            entry = (p.id, canon)
            exact[canon.lower()] = entry
            first = canon.split()[0].lower()
            first_candidates.setdefault(first, [])
            if entry not in first_candidates[first]:
                first_candidates[first].append(entry)

    for seg in segments:
        canon = " ".join(seg.speaker_label.strip().split())
        if not canon or canon.lower() == "speaker":
            continue
        if canon.lower() not in exact:
            entry = (seg.speaker_id, canon)
            exact[canon.lower()] = entry
            first = canon.split()[0].lower()
            first_candidates.setdefault(first, [])
            if all(existing[1].lower() != canon.lower() for existing in first_candidates[first]):
                first_candidates[first].append(entry)

    first_unique: dict[str, tuple[int | None, str] | None] = {
        first: (entries[0] if len(entries) == 1 else None)
        for first, entries in first_candidates.items()
    }
    return exact, first_unique


def validate_llm_action_items(
    payload: LLMActionItemsPayload,
    segments: list[TranscriptSegment],
    *,
    participants: list[Participant] | None = None,
) -> list[BuiltActionItem]:
    """Validate LLM-extracted action items against transcript citations, owners, and deadlines."""
    ordered = sorted(segments, key=lambda s: s.position)
    if not ordered:
        raise ValueError("Cannot validate action items for an empty transcript.")

    by_pos = {seg.position: seg for seg in ordered}
    valid_positions = set(by_pos.keys())
    exact_owners, first_owners = _build_meeting_owner_lookup(ordered, participants)

    built: list[BuiltActionItem] = []
    seen_texts: set[str] = set()
    seen_sigs: list[tuple[str | None, set[str]]] = []

    for item in payload.action_items:
        norm_task = " ".join(item.task.strip().split())
        if len(norm_task) < 4:
            continue

        if not item.source_segment_positions or any(
            pos not in valid_positions for pos in item.source_segment_positions
        ):
            raise ValueError("Action item cites non-existent transcript segment position.")

        cited_segs = [by_pos[pos] for pos in item.source_segment_positions]
        cited_blob = " ".join(f"{seg.speaker_label} {seg.text}" for seg in cited_segs).lower()
        cited_words = set(re.findall(r"[a-z0-9]+", cited_blob))

        quote_words = [w for w in re.findall(r"[a-z0-9]+", item.evidence_quote.lower()) if len(w) >= 3]
        if quote_words:
            overlap_count = sum(1 for w in quote_words if w in cited_words)
            if overlap_count / len(quote_words) < 0.35:
                raise ValueError("Action item evidence_quote is not supported by cited transcript segment(s).")

        assignee_id: int | None = None
        assignee_label: str | None = None
        if item.owner:
            owner_clean = " ".join(item.owner.strip().split())
            owner_lower = owner_clean.lower()
            if owner_lower not in {"unassigned", "unknown", "none", "n/a", "tbd"}:
                matched = exact_owners.get(owner_lower)
                if matched is None and " " not in owner_lower:
                    matched = first_owners.get(owner_lower)
                if matched is None:
                    raise ValueError(f"Action item assigns unsupported owner '{owner_clean}'.")
                assignee_id, assignee_label = matched

        deadline_text = " ".join(item.deadline_text.strip().split()) if item.deadline_text else None
        due_iso = item.due_date_iso.strip() if item.due_date_iso else None
        due_status = item.due_date_status

        if deadline_text:
            context_positions = {
                p
                for pos in item.source_segment_positions
                for p in (pos - 1, pos, pos + 1)
                if p in valid_positions
            }
            context_blob = " ".join(by_pos[p].text.lower() for p in context_positions)
            context_words = set(re.findall(r"[a-z0-9]+", context_blob))
            dl_words = [
                w for w in re.findall(r"[a-z0-9]+", deadline_text.lower())
                if w not in {"by", "on", "before", "until", "the", "at"}
            ]
            if dl_words and not any(w in context_words for w in dl_words):
                raise ValueError(f"Action item deadline '{deadline_text}' is not supported by transcript.")
            if due_status is None:
                due_status = "confirmed" if due_iso else "unresolved"
        else:
            due_iso = None
            due_status = None

        if due_iso:
            try:
                datetime.strptime(due_iso, "%Y-%m-%d")
            except ValueError:
                due_iso = None
                if deadline_text and due_status == "confirmed":
                    due_status = "unresolved"

        task_key = norm_task.lower()
        task_tokens = _action_similarity_tokens(norm_task)
        owner_key = assignee_label.lower() if assignee_label else None

        is_dup = task_key in seen_texts
        if not is_dup and task_tokens:
            for prev_owner, prev_tokens in seen_sigs:
                if prev_owner != owner_key or not prev_tokens:
                    continue
                union = len(task_tokens | prev_tokens)
                overlap = len(task_tokens & prev_tokens)
                if union > 0 and overlap / union >= 0.72:
                    is_dup = True
                    break
        if is_dup:
            continue

        seen_texts.add(task_key)
        seen_sigs.append((owner_key, task_tokens))

        primary_pos = min(item.source_segment_positions)
        primary_seg = by_pos[primary_pos]
        built.append(
            BuiltActionItem(
                text=norm_task[:240],
                assignee_id=assignee_id,
                assignee_label=assignee_label,
                position=len(built),
                due_date=due_iso,
                due_date_text=deadline_text[:120] if deadline_text else None,
                due_date_status=due_status,
                commitment_status=item.commitment_status,
                source_segment_id=getattr(primary_seg, "id", None),
                source_start_ms=primary_seg.start_ms,
            )
        )

    return built


_GENERIC_TOPIC_LABELS = {
    "action item", "action items", "agenda", "date", "dates", "detail", "details",
    "discussion", "discussions", "finding", "findings", "follow up", "follow-up",
    "followup", "general", "improve", "improvement", "improvements", "improving",
    "issue", "issues", "meeting", "meetings", "next step", "next steps", "note",
    "notes", "overview", "plan", "planning", "plans", "prepare", "preparing",
    "progress", "question", "questions", "recap", "report", "reports",
    "responsible", "responsibility", "review", "reviewing", "reviews", "speaker",
    "status", "summary", "sync", "task", "tasks", "team", "topic", "topics",
    "update", "updates", "updating", "work",
}

_TOPIC_GLUE_WORDS = {"and", "or", "for", "of", "the", "in", "on", "to", "with", "vs"}

_CLOSING_REMARK_RE = re.compile(
    r"^(?:thanks(?:,?\s*everyone)?|thank you(?:,?\s*everyone)?|sounds good|great|"
    r"meeting adjourned|adjourned|goodbye|bye|see you(?: soon| next week)?|have a great \w+)[.!,\s]*$",
    re.IGNORECASE,
)


def _topic_stem_tokens(label: str) -> set[str]:
    stems: set[str] = set()
    for word in re.findall(r"[a-z0-9]+", label.lower()):
        if word in _TOPIC_GLUE_WORDS or word in _GENERIC_TOPIC_LABELS:
            continue
        if len(word) >= 4:
            stems.add(word[:5])
        elif word.upper() in {"AI", "API", "UI", "UX", "QA", "SQL", "SSO", "VTT"}:
            stems.add(word)
    return stems


def format_structured_notes(notes: LLMStructuredNotes) -> str:
    """Render grounded Phase 4 notes cleanly for Notepad Notes pane and exports."""
    sections: list[str] = []

    if notes.meeting_purpose and notes.meeting_purpose.strip():
        purpose = " ".join(notes.meeting_purpose.strip().split())
        sections.append(f"Meeting purpose:\n{purpose}")

    bullet_sections: tuple[tuple[str, list[str]], ...] = (
        ("Discussion highlights", notes.discussion_highlights),
        ("Key findings and metrics", notes.key_findings_and_metrics),
        ("Decisions made", notes.decisions_made),
        ("Open questions and unresolved issues", notes.open_questions_and_unresolved),
        ("Risks and blockers", notes.risks_and_blockers),
    )
    for heading, items in bullet_sections:
        cleaned_items: list[str] = []
        seen_bullets: set[str] = set()
        for raw in items:
            line = " ".join(raw.strip().lstrip("-•* ").split())
            if len(line) < 4:
                continue
            key = line.lower()
            if key in seen_bullets:
                continue
            seen_bullets.add(key)
            cleaned_items.append(f"- {line}")
        if cleaned_items:
            sections.append(f"{heading}:\n" + "\n".join(cleaned_items))

    return "\n\n".join(sections).strip()


def _is_closing_only_span(span_segments: list[TranscriptSegment]) -> bool:
    if not span_segments or len(span_segments) > 2:
        return False
    combined = " ".join(seg.text.strip() for seg in span_segments if seg.text.strip())
    if not combined:
        return True
    if re.search(r"\d", combined):
        return False
    clauses = [c.strip() for c in re.split(r"[.!?]+", combined) if c.strip()]
    if clauses and all(_CLOSING_REMARK_RE.match(c) for c in clauses):
        return True
    words = [w.lower() for w in re.findall(r"[a-z0-9]+", combined)]
    non_closing = [
        w for w in words
        if w not in {"thanks", "thank", "you", "everyone", "meeting", "adjourned", "sounds", "good", "bye", "ok", "okay", "great"}
    ]
    return len(non_closing) <= 2


_TENTATIVE_OR_DEFERRED_DECISION_RE = re.compile(
    r"\b(?:not approved|unapproved|deferred|tentative|pending|maybe|might|could consider)\b",
    re.IGNORECASE,
)
_FOLLOWUP_REVIEW_DECISION_RE = re.compile(
    r"\b(?:progress review|follow-up (?:review|meeting)|next (?:review|meeting))\b",
    re.IGNORECASE,
)
_OVERSTATED_SCHEDULED_RE = re.compile(
    r"\b(?:is|are|was|were)\s+scheduled\s+(?:for|on)\b",
    re.IGNORECASE,
)


def _sanitize_note_decision_classification(
    notes: LLMStructuredNotes,
    ordered: list[TranscriptSegment],
) -> LLMStructuredNotes:
    """Keep proposed follow-ups and deferred/unapproved items out of Decisions made."""
    transcript_blob = " ".join(seg.text.lower() for seg in ordered)
    transcript_confirms_schedule = any(
        kw in transcript_blob for kw in ("scheduled", "booked", "calendar invite")
    )

    clean_highlights = list(notes.discussion_highlights)
    clean_decisions: list[str] = []
    clean_unresolved = list(notes.open_questions_and_unresolved)

    def _soften_schedule(text: str) -> str:
        if not transcript_confirms_schedule and _OVERSTATED_SCHEDULED_RE.search(text):
            return _OVERSTATED_SCHEDULED_RE.sub("was proposed for", text)
        return text

    clean_highlights = [_soften_schedule(item) for item in clean_highlights]

    for item in notes.decisions_made:
        normalized = _soften_schedule(item)
        if _TENTATIVE_OR_DEFERRED_DECISION_RE.search(normalized):
            if len(clean_unresolved) < 6:
                clean_unresolved.append(normalized)
            continue
        if _FOLLOWUP_REVIEW_DECISION_RE.search(normalized) and not transcript_confirms_schedule:
            if len(clean_highlights) < 6:
                clean_highlights.append(normalized)
            continue
        clean_decisions.append(item)

    return LLMStructuredNotes(
        meeting_purpose=notes.meeting_purpose,
        discussion_highlights=clean_highlights[:6],
        key_findings_and_metrics=list(notes.key_findings_and_metrics),
        decisions_made=clean_decisions[:6],
        open_questions_and_unresolved=clean_unresolved[:6],
        risks_and_blockers=list(notes.risks_and_blockers),
        evidence_segment_positions=list(notes.evidence_segment_positions),
    )


def validate_topics_chapters_and_notes(
    payload: LLMTopicsChaptersNotesPayload,
    segments: list[TranscriptSegment],
    *,
    participants: list[Participant] | None = None,
    meeting_title: str | None = None,
    meeting_started_at: datetime | None = None,
) -> tuple[list[str], list[BuiltChapter], str]:
    """
    Validate LLM-generated topics, discussion chapters, and structured notes against transcript evidence.
    Raises ValueError when topics are purely generic/ungrounded, chapter bounds/order fail,
    or chapters/notes introduce unsupported numbers or names.
    """
    ordered = sorted(segments, key=lambda s: s.position)
    if not ordered:
        raise ValueError("Cannot validate Phase 4 insights for an empty transcript.")

    by_pos = {seg.position: seg for seg in ordered}
    valid_positions = set(by_pos.keys())
    transcript_words: set[str] = set()
    for seg in ordered:
        transcript_words.update(re.findall(r"[a-z0-9]+", seg.text.lower()))
    if meeting_title:
        transcript_words.update(re.findall(r"[a-z0-9]+", meeting_title.lower()))
    transcript_prefixes = {w[:4] for w in transcript_words if len(w) >= 4}

    # 1. Validate and deduplicate topics (normalized lowercase storage matching Topic.label).
    cleaned_topics: list[str] = []
    seen_topic_labels: set[str] = set()
    seen_topic_stems: list[set[str]] = []

    for entry in payload.topics:
        if not entry.evidence_segment_positions or any(
            pos not in valid_positions for pos in entry.evidence_segment_positions
        ):
            raise ValueError("Topic cites non-existent transcript segment position.")

        norm = normalize_topic(entry.label)[:80].strip()
        if not norm or norm in _GENERIC_TOPIC_LABELS or norm.isdigit():
            continue

        words = re.findall(r"[a-z0-9]+", norm)
        meaningful = [
            w for w in words
            if w not in _TOPIC_GLUE_WORDS
            and w not in _STOPWORDS
            and w not in _GENERIC_TOPIC_LABELS
            and not w.isdigit()
        ]
        if not meaningful:
            continue

        _validate_grounded_text_facts(
            entry.label,
            ordered,
            participants=participants,
            meeting_title=meeting_title,
            meeting_started_at=meeting_started_at,
            context_label="Generated topic",
            check_proper_names=False,
        )

        # Require at least one non-generic token grounded in transcript/title vocabulary.
        if not any(
            w in transcript_words or (len(w) >= 4 and w[:4] in transcript_prefixes)
            for w in meaningful
        ):
            continue

        stems = _topic_stem_tokens(norm)
        if norm in seen_topic_labels:
            continue
        if stems and any(
            stems <= prev or prev <= stems or (len(stems & prev) / len(stems | prev)) >= 0.70
            for prev in seen_topic_stems
        ):
            continue

        seen_topic_labels.add(norm)
        if stems:
            seen_topic_stems.append(stems)
        cleaned_topics.append(norm)
        if len(cleaned_topics) == 8:
            break

    if not cleaned_topics:
        raise ValueError("Generated topics contained no substantive transcript-grounded themes.")

    # 2. Validate discussion chapters in chronological non-overlapping order.
    sorted_raw_chapters = sorted(payload.chapters, key=lambda c: (c.start_segment_pos, c.end_segment_pos))
    validated_spans: list[tuple[str, str, int, int]] = []
    prev_end_pos = -1

    for ch in sorted_raw_chapters:
        title = " ".join(ch.title.strip().split())[:120]
        body = " ".join(ch.description.strip().split())[:320]
        if len(title) < 3 or len(body) < 8:
            raise ValueError("Chapter title or description is too short.")
        if title.count("&") >= 2:
            raise ValueError("Chapter title appears to be a keyword concatenation.")
        if ch.start_segment_pos not in valid_positions or ch.end_segment_pos not in valid_positions:
            raise ValueError("Chapter cites non-existent segment position.")

        start_pos = ch.start_segment_pos
        end_pos = ch.end_segment_pos
        if start_pos == prev_end_pos and start_pos < end_pos:
            start_pos = prev_end_pos + 1
        if start_pos <= prev_end_pos or end_pos < start_pos:
            raise ValueError("Chapters overlap or are out of chronological order.")

        _validate_grounded_text_facts(
            title,
            ordered,
            participants=participants,
            meeting_title=meeting_title,
            meeting_started_at=meeting_started_at,
            context_label="Generated chapter title",
            check_proper_names=False,
        )
        _validate_grounded_text_facts(
            body,
            ordered,
            participants=participants,
            meeting_title=meeting_title,
            meeting_started_at=meeting_started_at,
            context_label="Generated chapter",
            check_proper_names=True,
        )

        validated_spans.append((title, body, start_pos, end_pos))
        prev_end_pos = end_pos

    if not validated_spans:
        raise ValueError("Generated output contained no valid chapters.")

    # Prevent trailing isolated closing-remark chapters by folding them into the prior chapter.
    if len(validated_spans) >= 2:
        _, _, last_start, last_end = validated_spans[-1]
        tail_segs = [seg for seg in ordered if last_start <= seg.position <= last_end]
        if _is_closing_only_span(tail_segs):
            prev_title, prev_body, prev_start, _ = validated_spans[-2]
            validated_spans[-2] = (prev_title, prev_body, prev_start, last_end)
            validated_spans.pop()

    chapters: list[BuiltChapter] = []
    for pos, (title, body, start_pos, end_pos) in enumerate(validated_spans):
        start_ms = by_pos[start_pos].start_ms
        end_ms = by_pos[end_pos].end_ms
        if end_ms < start_ms or start_ms < ordered[0].start_ms or end_ms > ordered[-1].end_ms:
            raise ValueError("Chapter timestamps fall outside transcript duration.")
        chapters.append(
            BuiltChapter(
                title=title,
                start_ms=start_ms,
                end_ms=end_ms,
                body=body,
                position=pos,
            )
        )

    # 3. Validate structured notes & grounding.
    if not payload.notes.evidence_segment_positions or any(
        pos not in valid_positions for pos in payload.notes.evidence_segment_positions
    ):
        raise ValueError("Structured notes cite non-existent transcript segment position.")

    sanitized_notes = _sanitize_note_decision_classification(payload.notes, ordered)
    formatted_notes = format_structured_notes(sanitized_notes)
    if len(formatted_notes) < 20:
        raise ValueError("Structured notes content is unexpectedly empty.")

    _validate_grounded_text_facts(
        formatted_notes,
        ordered,
        participants=participants,
        meeting_title=meeting_title,
        meeting_started_at=meeting_started_at,
        context_label="Generated notes",
    )

    return cleaned_topics, chapters, formatted_notes


def validate_grounded_llm_payload(
    payload: LLMInsightsPayload,
    segments: list[TranscriptSegment],
    participants: list[Participant] | None = None,
) -> ExtractiveNotes:
    """
    Validate full LLM structured output against transcript segment bounds and participants.

    NOTE FOR PHASES 3 & 5 (ACTION-ITEM USER-EDIT PRESERVATION):
    Before enabling LLM action-item regeneration on existing meetings, add an additive
    `is_user_edited` (Boolean, default False) and/or `origin` column on `ActionItem`,
    mark rows created or patched via `action_item_service` as user-edited, and filter
    regeneration so completed (`completed=True`) and user-edited tasks are never
    overwritten or duplicated.
    """
    ordered = sorted(segments, key=lambda s: s.position)
    if not ordered:
        raise ValueError("Cannot validate insights for an empty transcript.")

    by_pos = {seg.position: seg for seg in ordered}
    max_pos = ordered[-1].position

    participant_by_lower: dict[str, tuple[int | None, str]] = {}
    if participants:
        for p in participants:
            participant_by_lower[p.name.strip().lower()] = (p.id, p.name)
    for seg in ordered:
        lbl = seg.speaker_label.strip()
        if lbl and lbl.lower() != "speaker" and lbl.lower() not in participant_by_lower:
            participant_by_lower[lbl.lower()] = (seg.speaker_id, lbl)

    chapters: list[BuiltChapter] = []
    for pos, ch in enumerate(payload.chapters):
        start_pos = min(max(0, ch.start_segment_pos), max_pos)
        start_seg = by_pos.get(start_pos, ordered[0])
        chapters.append(
            BuiltChapter(
                title=ch.title.strip()[:120],
                start_ms=start_seg.start_ms,
                body=ch.summary.strip()[:280],
                position=pos,
            )
        )

    action_items: list[BuiltActionItem] = []
    seen_texts: set[str] = set()
    for item in payload.action_items:
        norm_text = " ".join(item.text.strip().split())
        if not norm_text or norm_text.lower() in seen_texts:
            continue
        seen_texts.add(norm_text.lower())

        seg_pos = min(max(0, item.source_segment_pos), max_pos)
        src_seg = by_pos.get(seg_pos)

        assignee_id: int | None = None
        assignee_label: str | None = None
        if item.owner:
            owner_key = " ".join(item.owner.strip().split()).lower()
            matched = participant_by_lower.get(owner_key)
            if matched is not None:
                assignee_id, assignee_label = matched

        action_items.append(
            BuiltActionItem(
                text=norm_text[:240],
                assignee_id=assignee_id,
                assignee_label=assignee_label,
                position=len(action_items),
                due_date=item.due_date_iso,
                due_date_text=item.deadline_text,
                due_date_status=item.due_date_status,
                commitment_status=item.commitment_status,
                source_segment_id=getattr(src_seg, "id", None) if src_seg else None,
                source_start_ms=src_seg.start_ms if src_seg else None,
            )
        )

    topics = [
        " ".join(t.topic.strip().lower().split())[:80]
        for t in payload.topics
        if t.topic.strip()
    ]

    return ExtractiveNotes(
        overview=" ".join(payload.summary.overview.strip().split()),
        notes=" ".join(payload.summary.notes.strip().split()),
        key_points=[" ".join(kp.strip().split()) for kp in payload.key_points if kp.strip()],
        chapters=chapters,
        topics=topics,
        action_items=action_items,
    )


class AIInsightsService:
    """
    Provider-independent meeting intelligence orchestrator.

    Phase 2 generates contextual Summary (overview) and Key Points via LLM with strict
    grounding validation and deterministic extractive fallback.
    """

    def __init__(self, router: LLMRouter | None = None) -> None:
        self._router = router or build_default_llm_router()

    def is_llm_available(self) -> bool:
        return self._router.has_configured_provider()

    def _build_metadata_header(
        self,
        *,
        meeting_title: str | None,
        participants: list[Participant] | None,
        meeting_started_at: datetime | None,
    ) -> str:
        header_lines: list[str] = []
        if meeting_title and meeting_title.strip():
            header_lines.append(f"Meeting title: {meeting_title.strip()}")
        if meeting_started_at is not None:
            header_lines.append(f"Meeting date: {meeting_started_at.strftime('%Y-%m-%d')}")
        if participants:
            header_lines.append("Participants: " + ", ".join(p.name for p in participants))
        return "\n".join(header_lines)

    def _generate_chunked_summary_and_key_points(
        self,
        lines: list[str],
        header: str,
    ) -> LLMSummaryAndKeyPointsPayload:
        """Partition long transcripts into bounded context chunks, then synthesize cleanly."""
        chunks: list[list[str]] = []
        current: list[str] = []
        cur_len = 0
        for line in lines:
            if current and cur_len + len(line) + 1 > _CHUNK_CHAR_LIMIT:
                chunks.append(current)
                current = [line]
                cur_len = len(line)
            else:
                current.append(line)
                cur_len += len(line) + 1
        if current:
            chunks.append(current)

        chunk_outputs: list[LLMSummaryAndKeyPointsPayload] = []
        for idx, chunk in enumerate(chunks, start=1):
            prompt = (
                f"{header}\nPart {idx} of {len(chunks)}:\n\n"
                + "\n".join(chunk)
            ).strip()
            chunk_outputs.append(
                self._router.generate_structured(
                    system_prompt=_SUMMARY_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    response_schema=LLMSummaryAndKeyPointsPayload,
                )
            )

        synthesis_lines: list[str] = []
        for idx, part in enumerate(chunk_outputs, start=1):
            ev = ",".join(str(p) for p in part.overview_evidence_positions)
            synthesis_lines.append(f"Section {idx} overview [pos={ev}]: {part.overview}")
            for kp in part.key_points:
                kp_ev = ",".join(str(p) for p in kp.evidence_segment_positions)
                synthesis_lines.append(f"- [pos={kp_ev}] {kp.point}")

        synthesis_prompt = (
            f"{header}\nSynthesize the following grounded section summaries into one unified meeting overview "
            f"and 4-8 non-repetitive key points preserving exact cited segment positions:\n\n"
            + "\n".join(synthesis_lines)
        ).strip()
        return self._router.generate_structured(
            system_prompt=_SUMMARY_SYSTEM_PROMPT,
            user_prompt=synthesis_prompt,
            response_schema=LLMSummaryAndKeyPointsPayload,
        )

    def generate_summary_and_key_points(
        self,
        segments: list[TranscriptSegment],
        *,
        participants: list[Participant] | None = None,
        meeting_title: str | None = None,
        meeting_started_at: datetime | None = None,
        fallback_notes: ExtractiveNotes | None = None,
    ) -> SummaryAndKeyPointsResult:
        """Generate grounded overview & key points using LLM, falling back to deterministic extraction."""
        ordered = sorted(segments, key=lambda s: s.position)
        if ordered and self.is_llm_available():
            try:
                header = self._build_metadata_header(
                    meeting_title=meeting_title,
                    participants=participants,
                    meeting_started_at=meeting_started_at,
                )
                lines = _format_transcript_lines(ordered)
                transcript_block = "\n".join(lines)
                if len(transcript_block) <= _SINGLE_PASS_CHAR_LIMIT:
                    user_prompt = f"{header}\n\nTranscript:\n{transcript_block}".strip()
                    raw = self._router.generate_structured(
                        system_prompt=_SUMMARY_SYSTEM_PROMPT,
                        user_prompt=user_prompt,
                        response_schema=LLMSummaryAndKeyPointsPayload,
                    )
                else:
                    raw = self._generate_chunked_summary_and_key_points(lines, header)

                overview, key_points = validate_summary_and_key_points(
                    raw,
                    ordered,
                    participants=participants,
                    meeting_title=meeting_title,
                    meeting_started_at=meeting_started_at,
                )
                return SummaryAndKeyPointsResult(
                    overview=overview,
                    key_points=key_points,
                    source="llm",
                )
            except (LLMProviderError, ValueError) as exc:
                logger.warning(
                    "Summary/key-point LLM generation fell back to extractive (%s): %s",
                    type(exc).__name__,
                    str(exc),
                )

        fallback = fallback_notes or build_extractive_notes(
            ordered,
            participants=participants,
            meeting_started_at=meeting_started_at,
        )
        return SummaryAndKeyPointsResult(
            overview=fallback.overview,
            key_points=fallback.key_points,
            source="extractive",
        )

    def _generate_chunked_action_items(
        self,
        lines: list[str],
        header: str,
    ) -> LLMActionItemsPayload:
        """Extract action items from long transcripts using overlapping segment windows."""
        chunks: list[list[str]] = []
        idx = 0
        while idx < len(lines):
            window: list[str] = []
            cur_len = 0
            end = idx
            while end < len(lines):
                line = lines[end]
                if window and cur_len + len(line) + 1 > _CHUNK_CHAR_LIMIT:
                    break
                window.append(line)
                cur_len += len(line) + 1
                end += 1
            chunks.append(window)
            if end >= len(lines):
                break
            idx = max(idx + 1, end - 2)  # 2-turn overlap across seams

        combined_items: list[LLMExtractedActionItem] = []
        for part_idx, chunk in enumerate(chunks, start=1):
            prompt = (
                f"{header}\nTranscript Part {part_idx} of {len(chunks)}:\n\n"
                + "\n".join(chunk)
            ).strip()
            res = self._router.generate_structured(
                system_prompt=_ACTION_ITEMS_SYSTEM_PROMPT,
                user_prompt=prompt,
                response_schema=LLMActionItemsPayload,
            )
            combined_items.extend(res.action_items)
        return LLMActionItemsPayload(action_items=combined_items[:20])

    def generate_action_items(
        self,
        segments: list[TranscriptSegment],
        *,
        participants: list[Participant] | None = None,
        meeting_title: str | None = None,
        meeting_started_at: datetime | None = None,
        fallback_notes: ExtractiveNotes | None = None,
    ) -> ActionItemsExtractionResult:
        """Extract grounded, deduplicated action items via LLM, falling back to deterministic rules."""
        ordered = sorted(segments, key=lambda s: s.position)
        if ordered and self.is_llm_available():
            try:
                header = self._build_metadata_header(
                    meeting_title=meeting_title,
                    participants=participants,
                    meeting_started_at=meeting_started_at,
                )
                lines = _format_transcript_lines(ordered)
                transcript_block = "\n".join(lines)
                if len(transcript_block) <= _SINGLE_PASS_CHAR_LIMIT:
                    user_prompt = f"{header}\n\nTranscript:\n{transcript_block}".strip()
                    raw = self._router.generate_structured(
                        system_prompt=_ACTION_ITEMS_SYSTEM_PROMPT,
                        user_prompt=user_prompt,
                        response_schema=LLMActionItemsPayload,
                    )
                else:
                    raw = self._generate_chunked_action_items(lines, header)

                validated_items = validate_llm_action_items(
                    raw,
                    ordered,
                    participants=participants,
                )
                return ActionItemsExtractionResult(items=validated_items, source="llm")
            except (LLMProviderError, ValueError) as exc:
                logger.warning(
                    "Action-item LLM extraction fell back to extractive (%s): %s",
                    type(exc).__name__,
                    str(exc),
                )

        fallback = fallback_notes or build_extractive_notes(
            ordered,
            participants=participants,
            meeting_started_at=meeting_started_at,
        )
        return ActionItemsExtractionResult(items=fallback.action_items, source="extractive")

    def _generate_chunked_topics_chapters_and_notes(
        self,
        ordered: list[TranscriptSegment],
        header: str,
    ) -> LLMTopicsChaptersNotesPayload:
        """Partition long transcripts into contiguous slices and consolidate topics/chapters/notes."""
        chunks: list[tuple[list[str], int, int]] = []
        current_lines: list[str] = []
        current_positions: list[int] = []
        cur_len = 0

        line_pairs = [
            (seg, f"[pos={seg.position} | {_format_ms_label(seg.start_ms)}] {seg.speaker_label}: {seg.text.strip()}")
            for seg in ordered
            if seg.text.strip()
        ]
        for seg, line in line_pairs:
            if current_lines and cur_len + len(line) + 1 > _CHUNK_CHAR_LIMIT:
                chunks.append((current_lines, current_positions[0], current_positions[-1]))
                current_lines = [line]
                current_positions = [seg.position]
                cur_len = len(line)
            else:
                current_lines.append(line)
                current_positions.append(seg.position)
                cur_len += len(line) + 1
        if current_lines:
            chunks.append((current_lines, current_positions[0], current_positions[-1]))

        chunk_outputs: list[LLMTopicsChaptersNotesPayload] = []
        merged_chapters: list[LLMDiscussionChapter] = []

        for idx, (chunk_lines, chunk_start_pos, chunk_end_pos) in enumerate(chunks, start=1):
            prompt = (
                f"{header}\nPart {idx} of {len(chunks)} (valid segment positions {chunk_start_pos}..{chunk_end_pos}):\n\n"
                + "\n".join(chunk_lines)
            ).strip()
            part = self._router.generate_structured(
                system_prompt=_TOPICS_CHAPTERS_NOTES_SYSTEM_PROMPT,
                user_prompt=prompt,
                response_schema=LLMTopicsChaptersNotesPayload,
            )
            chunk_outputs.append(part)
            for ch in sorted(part.chapters, key=lambda c: (c.start_segment_pos, c.end_segment_pos)):
                s_pos = max(chunk_start_pos, min(ch.start_segment_pos, chunk_end_pos))
                e_pos = max(s_pos, min(ch.end_segment_pos, chunk_end_pos))
                if merged_chapters and s_pos <= merged_chapters[-1].end_segment_pos:
                    s_pos = merged_chapters[-1].end_segment_pos + 1
                    if s_pos > e_pos:
                        continue
                merged_chapters.append(
                    LLMDiscussionChapter(
                        title=ch.title,
                        description=ch.description,
                        start_segment_pos=s_pos,
                        end_segment_pos=e_pos,
                    )
                )

        while len(merged_chapters) > 12:
            # Compact the tightest adjacent pair while keeping chronological bounds intact.
            best_idx = min(
                range(len(merged_chapters) - 1),
                key=lambda i: (
                    (merged_chapters[i].end_segment_pos - merged_chapters[i].start_segment_pos)
                    + (merged_chapters[i + 1].end_segment_pos - merged_chapters[i + 1].start_segment_pos)
                ),
            )
            left = merged_chapters[best_idx]
            right = merged_chapters[best_idx + 1]
            merged_chapters[best_idx : best_idx + 2] = [
                LLMDiscussionChapter(
                    title=left.title,
                    description=f"{left.description.rstrip('.')} {right.description}"[:320],
                    start_segment_pos=left.start_segment_pos,
                    end_segment_pos=right.end_segment_pos,
                )
            ]

        synth_lines: list[str] = []
        for idx, part in enumerate(chunk_outputs, start=1):
            topic_str = ", ".join(
                f"{t.label} [pos={','.join(str(p) for p in t.evidence_segment_positions)}]"
                for t in part.topics
            )
            ev = ",".join(str(p) for p in part.notes.evidence_segment_positions)
            synth_lines.append(f"Part {idx} topics: {topic_str}")
            synth_lines.append(f"Part {idx} notes [pos={ev}]:\n{format_structured_notes(part.notes)}")

        synth_prompt = (
            f"{header}\nConsolidate the following grounded section topics and notes into 3-8 unified "
            f"non-duplicate topics and one unified structured notes object preserving exact [pos=...] citations, "
            f"metrics, confirmed decisions, unapproved/tentative proposals, and risks:\n\n"
            + "\n\n".join(synth_lines)
        ).strip()
        consolidated = self._router.generate_structured(
            system_prompt=_TOPICS_CHAPTERS_NOTES_SYSTEM_PROMPT,
            user_prompt=synth_prompt,
            response_schema=_LLMTopicsAndNotesSynthesisPayload,
        )

        return LLMTopicsChaptersNotesPayload(
            topics=consolidated.topics,
            chapters=merged_chapters,
            notes=consolidated.notes,
        )

    def generate_topics_chapters_and_notes(
        self,
        segments: list[TranscriptSegment],
        *,
        participants: list[Participant] | None = None,
        meeting_title: str | None = None,
        meeting_started_at: datetime | None = None,
        fallback_notes: ExtractiveNotes | None = None,
    ) -> TopicsChaptersNotesResult:
        """Generate grounded topics, discussion chapters, and structured notes via LLM with safe fallback."""
        ordered = sorted(segments, key=lambda s: s.position)
        if ordered and self.is_llm_available():
            try:
                header = self._build_metadata_header(
                    meeting_title=meeting_title,
                    participants=participants,
                    meeting_started_at=meeting_started_at,
                )
                lines = _format_transcript_lines(ordered)
                transcript_block = "\n".join(lines)
                if len(transcript_block) <= _SINGLE_PASS_CHAR_LIMIT:
                    user_prompt = f"{header}\n\nTranscript:\n{transcript_block}".strip()
                    raw = self._router.generate_structured(
                        system_prompt=_TOPICS_CHAPTERS_NOTES_SYSTEM_PROMPT,
                        user_prompt=user_prompt,
                        response_schema=LLMTopicsChaptersNotesPayload,
                    )
                else:
                    raw = self._generate_chunked_topics_chapters_and_notes(ordered, header)

                topics, chapters, notes_text = validate_topics_chapters_and_notes(
                    raw,
                    ordered,
                    participants=participants,
                    meeting_title=meeting_title,
                    meeting_started_at=meeting_started_at,
                )
                return TopicsChaptersNotesResult(
                    topics=topics,
                    chapters=chapters,
                    notes=notes_text,
                    source="llm",
                )
            except (LLMProviderError, ValueError) as exc:
                logger.warning(
                    "Topics/chapters/notes LLM generation fell back to extractive (%s): %s",
                    type(exc).__name__,
                    str(exc),
                )

        fallback = fallback_notes or build_extractive_notes(
            ordered,
            participants=participants,
            meeting_started_at=meeting_started_at,
        )
        return TopicsChaptersNotesResult(
            topics=fallback.topics,
            chapters=fallback.chapters,
            notes=fallback.notes,
            source="extractive",
        )

    def generate_with_fallback(
        self,
        segments: list[TranscriptSegment],
        *,
        participants: list[Participant] | None = None,
        meeting_started_at: datetime | None = None,
        system_prompt: str = "",
        user_prompt: str = "",
    ) -> InsightsGenerationResult:
        """Full structured payload helper preserved from Phase 1."""
        if system_prompt.strip() and user_prompt.strip() and self.is_llm_available():
            try:
                raw_payload = self._router.generate_structured(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_schema=LLMInsightsPayload,
                )
                validated = validate_grounded_llm_payload(raw_payload, segments, participants)
                return InsightsGenerationResult(notes=validated, source="llm")
            except (LLMProviderError, ValueError) as exc:
                logger.warning("Falling back to deterministic extractive notes: %s", type(exc).__name__)

        fallback = build_extractive_notes(
            segments,
            participants=participants,
            meeting_started_at=meeting_started_at,
        )
        return InsightsGenerationResult(notes=fallback, source="extractive")
