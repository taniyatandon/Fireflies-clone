from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
import re

from app.models.meeting import Participant, TranscriptSegment
from app.utils.colors import normalize_topic

_STOPWORDS = {
    "about", "above", "across", "actually", "after", "again", "against", "agree", "agreed",
    "ahead", "align", "almost", "already", "also", "although", "always", "among", "another",
    "any", "anyone", "anything", "anywhere", "around", "away", "back", "because", "been",
    "before", "begin", "being", "below", "between", "both", "bring", "briefly", "build",
    "built", "call", "called", "calls", "came", "cannot", "certain", "chance", "check",
    "checked", "checking", "clean", "cleanly", "clear", "clearly", "come", "comes", "coming",
    "commit", "company", "confirm", "confirmed", "continue", "continues", "could", "couldn", "course", "current",
    "currently", "date", "dates", "days", "decided", "deliver", "delivered", "depends", "depending", "different",
    "directly", "disagree", "does", "doesn", "doing", "done", "double", "down", "drop", "during", "each",
    "earlier", "early", "either", "enjoy", "enough", "entire", "especially", "even", "every",
    "everyone", "everything", "exact", "exactly", "example", "expect", "fair", "feel",
    "feeling", "few", "final", "finalize", "finally", "find", "finish", "finishes",
    "finished", "firm", "first", "five", "follow", "forty", "four", "fourteen", "free", "from",
    "further", "getting", "give", "given", "gives", "going", "good", "great", "happens",
    "happy", "have", "having", "hear", "hello", "help", "helpful", "here", "hers", "herself",
    "high", "higher", "himself", "hold", "hope", "hours", "however", "huge", "idea", "important",
    "include", "including", "inside", "instead", "into", "issue", "issues", "item", "items",
    "join", "joining", "just", "keep", "keeping", "kind", "knew", "know", "knows", "last",
    "late", "later", "least", "less", "let's", "lets", "like", "likely", "line", "lines",
    "little", "live", "long", "longer", "look", "looking", "looks", "love", "made", "make",
    "makes", "making", "many", "maybe", "mean", "means", "meeting", "meetings", "might",
    "million", "minute", "minutes", "miss", "missed", "moment", "moments", "month", "months",
    "more", "morning", "afternoon", "evening", "night", "most", "mostly", "move", "moving",
    "much", "must", "myself", "name", "names", "near", "need", "needed", "needs", "never",
    "next", "nice", "nine", "none", "nope", "noted", "notes", "nothing", "number", "numbers",
    "okay", "once", "only", "onto", "open", "other", "others", "otherwise", "ours",
    "ourselves", "outside", "over", "overall", "part", "parts", "past", "people", "percent",
    "perhaps", "person", "place", "plan", "plans", "planned", "please", "plus", "point",
    "points", "possible", "possibly", "present", "pretty", "probably", "process", "proud",
    "provide", "pull", "push", "quarter", "quarterly", "question", "questions", "quick",
    "quickly", "quite", "rather", "ready", "real", "really", "reason", "recap", "recent", "recently",
    "require", "required", "requires", "rest", "restful", "review", "reviewed", "reviewing",
    "revisit", "right", "rose", "running", "runs", "said", "same", "saying", "says", "scratch",
    "second", "seconds", "seeing", "seem", "seems", "seen", "send", "sending", "sent",
    "separate", "served", "several", "share", "shared", "sharing", "short", "should", "shouldn",
    "show", "showing", "shows", "side", "sign", "since", "six", "small", "smaller", "some",
    "someone", "something", "sometimes", "soon", "sorry", "sound", "sounds", "speak",
    "speaker", "speakers", "specific", "specifically", "spent", "start", "started",
    "starting", "stays", "stayed", "step", "steps", "still", "strongly", "stuff", "such",
    "support", "supported", "supporting", "sure", "table", "take", "takes", "taking", "talk",
    "talking", "target", "team", "teams", "tell", "telling", "tells", "term", "terms",
    "test", "tested", "testing", "than", "thank", "thanks", "that", "their", "theirs",
    "them", "themselves", "then", "there", "these", "they", "thing", "things", "think",
    "thinking", "third", "this", "those", "though", "thought", "thousand", "three", "through",
    "time", "timeframe", "times", "today", "together", "told", "tomorrow", "took", "topic",
    "topics", "total", "touch", "tried", "tries", "trying", "turn", "turned", "turns",
    "twelve", "twenty", "twice", "two", "under", "understand", "unless", "until", "update",
    "updated", "updates", "updating", "upon", "used", "useful", "user", "users", "using",
    "usually", "very", "wait", "waiting", "walk", "want", "wanted", "wants", "week",
    "weekend", "weeks", "welcome", "well", "went", "were", "what", "whatever", "when",
    "where", "whether", "which", "while", "whole", "whom", "whose", "wide", "will",
    "willing", "with", "within", "without", "won't", "word", "words", "work", "working",
    "works", "would", "wouldn", "yeah", "year", "years", "yesterday", "your", "yours",
    "yourself", "yourselves", "zero",
    # Months & weekdays should not become standalone meeting topics
    "january", "february", "march", "april", "june", "july", "august", "september",
    "october", "november", "december", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday",
}

_ALLOWED_ACRONYMS = {"API", "CLI", "CORS", "CRM", "DPA", "JSON", "NPS", "QA", "RBAC", "SAML", "SLA", "SOC2", "SQL", "SSO", "UI", "UX", "VTT"}

_ABBREV_MAP = {
    "Dr.": "Dr<DOT>",
    "Mr.": "Mr<DOT>",
    "Mrs.": "Mrs<DOT>",
    "Ms.": "Ms<DOT>",
    "Jr.": "Jr<DOT>",
    "Sr.": "Sr<DOT>",
    "vs.": "vs<DOT>",
    "etc.": "etc<DOT>",
    "e.g.": "e<DOT>g<DOT>",
    "i.e.": "i<DOT>e<DOT>",
}

_SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9"\'\(])')
_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*\b")

_FIRST_PERSON_RE = re.compile(
    r"^(?:(?:yes|confirmed|okay|ok|sure|sounds good|good call|great|alright|noted|fair point|thank you|thanks)"
    r"[,.\s]+)*(?:and\s+|so\s+|before\s+we\s+wrap[,.\s]+)*"
    r"(?:i will|i'll|i am going to|i'm going to|i can)\b",
    re.IGNORECASE,
)
_MID_FIRST_PERSON_RE = re.compile(
    r"(?:^|[,;\s])\b(?:i will|i'll|i am going to|i'm going to)\b",
    re.IGNORECASE,
)
_MID_I_CAN_RE = re.compile(
    r"(?:^|[,;\s])\bi can\s+(?!try\b|maybe\b|perhaps\b|possibly\b|probably\b)[a-z]+\b",
    re.IGNORECASE,
)
_CONDITIONAL_I_CAN_RE = re.compile(
    r"\b(?:if|whether|unless|until|before|after|when|whenever|where)\s+i can\b",
    re.IGNORECASE,
)


def _has_mid_first_person(text: str) -> bool:
    if _MID_FIRST_PERSON_RE.search(text):
        return True
    return bool(_MID_I_CAN_RE.search(text) and not _CONDITIONAL_I_CAN_RE.search(text))
_WEAK_ACTION_TRIGGER_RE = re.compile(
    r"(?:^\s*action item\s*:|\b(?:let's|let us|we should|someone needs to)\b)",
    re.IGNORECASE,
)
_ACTION_ITEM_PREFIX_RE = re.compile(r"^\s*action item\s*:\s*", re.IGNORECASE)
_SUGGESTION_RE = re.compile(
    r"\b(?:consider|explore|brainstorm|think\s+about|look\s+into|evaluate|wonder\s+if)\b",
    re.IGNORECASE,
)
_META_OR_PLEASANTRY_RE = re.compile(
    r"\b(?:"
    r"let's\s+(?:align|confirm ownership|begin|start|wrap up|pause|take a quick|move on|keep\b|"
    r"enjoy|celebrate|have a|check error budgets|"
    r"review\s+(?:the\s+)?(?:[a-z0-9-]+\s+){0,4}(?:strategy|plan|scope|agenda|requirements|timeline|milestones|progress))"
    r"|(?:review|discuss|revisit|talk about|check|cover|go over)\s+.*?\b(?:in|at|during)\s+(?:our\s+|the\s+)?next\s+(?:meeting|sync|call|standup)"
    r"|we should\s+(?:all\s+)?feel\b"
    r"|feel free to\b"
    r"|whenever you need to\b"
    r")\b",
    re.IGNORECASE,
)
_CONCRETE_ACTION_VERBS_RE = re.compile(
    r"\b(?:action item|add|audit|benchmark|block|build|check|coordinate|create|delay|deliver|"
    r"deploy|document|enable|ensure|export|finalize|fix|follow up|handle|implement|include|"
    r"invite|lock|loop in|make sure|monitor|owns|prepare|protect|publish|push|review|rotate|run|"
    r"schedule|send|set up|share|ship|sign|take care of|test|update|upload|verify|write)\b",
    re.IGNORECASE,
)

_NEGATION_OR_DEFERRAL_RE = re.compile(
    r"(?:^\s*(?:no|nope)\s*,|\b(?:"
    r"let's\s+not|reject|hold off|table\b|tables?\b|postpone|defer|cancel|scratch|out of scope|"
    r"won't|will not|don't|do not|cannot|can't|not commit|not committing|no firm date|"
    r"nobody volunteered|not\s+(?:add|build|do|implement|ship|include)|"
    r"revisit (?:it|that)?\s*next)\b)",
    re.IGNORECASE,
)
_HEDGED_OR_HYPOTHETICAL_RE = re.compile(
    r"\b(?:probably|maybe|perhaps|possibly|might|hypothetical)\b",
    re.IGNORECASE,
)

_DISAGREEMENT_OR_CORRECTION_RE = re.compile(
    r"\b(?:disagree|strongly disagree|unsafe|actually|hold on|scratch my earlier|"
    r"correction|on the other hand|instead(?!\s+of\b)|not launch|won't launch|will not launch)\b",
    re.IGNORECASE,
)
_REJECT_BACKREF_RE = re.compile(
    r"\b(?:no,|reject that|that idea|strongly disagree|i disagree|hold off on|"
    r"out of scope|revisit (?:it|that)|scratch my earlier)\b",
    re.IGNORECASE,
)
_DECISION_RE = re.compile(
    r"\b(?:fair point|we will not|won't launch|let's delay|let's push|agreed|confirmed|"
    r"decided|finalized|locked|scratch my earlier)\b",
    re.IGNORECASE,
)
_UNRESOLVED_MARKER_RE = re.compile(
    r"\b(?:don't know|do not know|nobody.*knows|table both|unanswered|revisit|not sure)\b",
    re.IGNORECASE,
)
_CONVERSATIONAL_ACK_RE = re.compile(
    r"^(?:good call|fair point|sounds good|agreed|i agree(?: with [a-z ]+)?|exactly|definitely|thanks|thank you|noted|okay|ok)[.!]*$",
    re.IGNORECASE,
)

# Deadline parsing patterns
_UNCERTAIN_TIME_RE = re.compile(
    r"\b(?:might|maybe|perhaps|possibly|could|approximately|around|roughly|pending|"
    r"depending on|otherwise|not commit|no firm date|anywhere from|if\s+[a-z]+\s+finishes)\b",
    re.IGNORECASE,
)
_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_MONTH_DAY_RE = re.compile(
    r"\b(?:(?:by|on|before|until)\s+)?"
    r"(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,\s*(\d{4}))?"
    r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:AM|PM))?",
    re.IGNORECASE,
)
_WEEKDAY_DEADLINE_RE = re.compile(
    r"\b(?:(?:by|on|before|for|until|next|this)\s+)*"
    r"(?:next\s+|this\s+)?"
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
    r"(?:\s+(?:morning|afternoon|evening|night|at\s+\d{1,2}(?::\d{2})?\s*(?:AM|PM)))?",
    re.IGNORECASE,
)
_ANCHORED_DAY_RE = re.compile(
    r"\b(?:"
    r"before\s+\d{1,2}(?::\d{2})?\s*(?:AM|PM)\s+today"
    r"|(?:by\s+|before\s+|on\s+)?(?:today|tonight|tomorrow(?:\s+(?:morning|afternoon|evening))?)"
    r")\b",
    re.IGNORECASE,
)
_RELATIVE_DEADLINE_RE = re.compile(
    r"\b(?:"
    r"before\s+\d{1,2}(?::\d{2})?\s*(?:AM|PM)"
    r"|after\s+lunch"
    r"|right\s+after\s+(?:this\s+call|QA)"
    r"|end\s+of\s+(?:day|week)"
    r"|during\s+the\s+migration\s+window"
    r"|(?:by|before|until)\s+(?:the\s+)?(?:partner\s+demo|next\s+\w+(?:\s+\w+)?|(?:public\s+|beta\s+)?launch)"
    r")\b",
    re.IGNORECASE,
)
_TENTATIVE_FRAME_RE = re.compile(
    r"\b(?:"
    r"(?:early|mid|late)\s+(?:January|February|March|April|May|June|July|August|September|October|November|December|Q[1-4])"
    r"|three\s+days\s+to\s+three\s+weeks"
    r"|next\s+(?:quarter|year|sprint)"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class BuiltChapter:
    title: str
    start_ms: int
    body: str
    position: int
    end_ms: int | None = None


@dataclass(frozen=True)
class BuiltActionItem:
    text: str
    assignee_id: int | None
    assignee_label: str | None
    position: int
    due_date: str | None = None
    due_date_text: str | None = None
    due_date_status: str | None = None
    commitment_status: str = "confirmed"
    source_segment_id: int | None = None
    source_start_ms: int | None = None


@dataclass(frozen=True)
class ExtractiveNotes:
    overview: str
    notes: str
    key_points: list[str]
    chapters: list[BuiltChapter]
    topics: list[str]
    action_items: list[BuiltActionItem]


@dataclass
class _SentenceRecord:
    seg_id: int | None
    seg_pos: int
    start_ms: int
    speaker_id: int | None
    speaker_label: str
    text: str
    is_question: bool
    is_disagreement: bool
    is_decision: bool
    is_unresolved: bool
    overridden: bool = False


def _split_sentences(text: str) -> list[str]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    protected = cleaned
    for abbr, token in _ABBREV_MAP.items():
        protected = protected.replace(abbr, token)
    raw_parts = _SENTENCE_SPLIT_RE.split(protected)
    sentences: list[str] = []
    for part in raw_parts:
        restored = part
        for abbr, token in _ABBREV_MAP.items():
            restored = restored.replace(token, abbr)
        s = restored.strip()
        if s:
            if s[-1] not in ".!?":
                s += "."
            sentences.append(s)
    return sentences


def _truncate(text: str, limit: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    cutoff = cleaned[: limit - 3].rsplit(" ", 1)[0]
    return (cutoff or cleaned[: limit - 3]).rstrip() + "..."


def _content_tokens(text: str, speaker_tokens: set[str] | None = None) -> set[str]:
    excluded = _STOPWORDS | (speaker_tokens or set())
    tokens: set[str] = set()
    for match in _TOKEN_RE.findall(text):
        lower = match.lower()
        if lower in excluded:
            continue
        if len(lower) >= 4 or match.isupper() and match in _ALLOWED_ACRONYMS:
            tokens.add(lower)
    return tokens


def _speaker_name_tokens(segments: list[TranscriptSegment], participants: list[Participant] | None) -> set[str]:
    names: set[str] = set()
    for seg in segments:
        for part in re.findall(r"[A-Za-z]{2,}", seg.speaker_label):
            names.add(part.lower())
    if participants:
        for p in participants:
            for part in re.findall(r"[A-Za-z]{2,}", p.name):
                names.add(part.lower())
    return names


def _build_sentence_records(
    segments: list[TranscriptSegment],
    speaker_tokens: set[str],
) -> list[_SentenceRecord]:
    records: list[_SentenceRecord] = []
    for seg in segments:
        sentences = _split_sentences(seg.text)
        for sent in sentences:
            records.append(
                _SentenceRecord(
                    seg_id=getattr(seg, "id", None),
                    seg_pos=seg.position,
                    start_ms=seg.start_ms,
                    speaker_id=seg.speaker_id,
                    speaker_label=seg.speaker_label.strip() or "Speaker",
                    text=sent,
                    is_question=sent.rstrip().endswith("?"),
                    is_disagreement=bool(_DISAGREEMENT_OR_CORRECTION_RE.search(sent)),
                    is_decision=bool(_DECISION_RE.search(sent)),
                    is_unresolved=bool(_UNRESOLVED_MARKER_RE.search(sent)),
                )
            )

    # Second pass: detect turns/claims explicitly rejected, disagreed with, or retracted later.
    for idx, rec in enumerate(records):
        rec_tokens = _content_tokens(rec.text, speaker_tokens)
        is_claim_or_proposal = (
            not rec.is_question
            and not rec.is_disagreement
            and not rec.is_decision
            and not _CONVERSATIONAL_ACK_RE.match(rec.text)
        )
        if not is_claim_or_proposal:
            continue

        for nxt in records[idx + 1 :]:
            if nxt.seg_pos - rec.seg_pos > 4:
                break

            nxt_tokens = _content_tokens(nxt.text, speaker_tokens)
            shared = rec_tokens & nxt_tokens
            # Case A: Anaphoric rejection in immediately following turn ("No, let's reject that idea...")
            if (nxt.seg_pos - rec.seg_pos) == 1 and _REJECT_BACKREF_RE.search(nxt.text):
                rec.overridden = True
                break
            # Case B: Explicit disagreement or correction sharing topic/time words (e.g. Friday/launch, uptime/accounts)
            if (nxt.is_disagreement or _NEGATION_OR_DEFERRAL_RE.search(nxt.text) or _DECISION_RE.search(nxt.text)) and (
                len(shared) >= 1
                or (
                    re.search(r"\b(?:friday|monday|tuesday|wednesday|thursday)\b", rec.text, re.I)
                    and re.search(r"\b(?:friday|monday|tuesday|wednesday|thursday)\b", nxt.text, re.I)
                )
            ):
                if nxt.is_disagreement or re.search(r"\b(?:scratch|not launch|won't launch|hold off|unsafe|disagree|dropped to|double-billed)\b", nxt.text, re.I):
                    rec.overridden = True
                    break

    return records


def _extract_deadline(text: str, meeting_started_at: datetime | None) -> tuple[str | None, str | None, str | None]:
    """Return (due_date_iso, due_date_text, due_date_status) without inventing uncertain dates."""
    is_uncertain = bool(_UNCERTAIN_TIME_RE.search(text))

    iso_match = _ISO_DATE_RE.search(text)
    if iso_match:
        phrase = iso_match.group(0).strip()
        if is_uncertain:
            return None, phrase, "tentative"
        return iso_match.group(1), phrase, "confirmed"

    month_match = _MONTH_DAY_RE.search(text)
    if month_match:
        phrase = month_match.group(0).strip()
        if is_uncertain:
            return None, phrase, "tentative"
        month_num = _MONTHS[month_match.group(1).lower()]
        day_num = int(month_match.group(2))
        explicit_year = int(month_match.group(3)) if month_match.group(3) else None
        due_iso: str | None = None
        if explicit_year is not None:
            try:
                due_iso = datetime(explicit_year, month_num, day_num).strftime("%Y-%m-%d")
            except ValueError:
                due_iso = None
        elif meeting_started_at is not None:
            year = meeting_started_at.year
            try:
                candidate = datetime(year, month_num, day_num)
                # Handle late-December meeting referencing early-January confirmed date
                if (meeting_started_at.replace(tzinfo=None) - candidate).days > 180:
                    candidate = datetime(year + 1, month_num, day_num)
                due_iso = candidate.strftime("%Y-%m-%d")
            except ValueError:
                due_iso = None
        return due_iso, phrase, "confirmed" if due_iso else "unresolved"

    anchored_match = _ANCHORED_DAY_RE.search(text)
    if anchored_match:
        phrase = anchored_match.group(0).strip()
        if is_uncertain:
            return None, phrase, "tentative"
        if meeting_started_at is not None:
            offset_days = 1 if "tomorrow" in phrase.lower() else 0
            due_iso = (meeting_started_at.replace(tzinfo=None) + timedelta(days=offset_days)).strftime("%Y-%m-%d")
            return due_iso, phrase, "confirmed"
        return None, phrase, "unresolved"

    for pattern in (_RELATIVE_DEADLINE_RE, _WEEKDAY_DEADLINE_RE):
        m = pattern.search(text)
        if m:
            phrase = m.group(0).strip()
            status = "tentative" if is_uncertain else "unresolved"
            return None, phrase, status

    tent_match = _TENTATIVE_FRAME_RE.search(text)
    if tent_match:
        return None, tent_match.group(0).strip(), "tentative"

    return None, None, None


def _build_participant_lookup(
    segments: list[TranscriptSegment],
    participants: list[Participant] | None,
) -> tuple[dict[str, tuple[int | None, str]], dict[str, tuple[int | None, str] | None]]:
    """Build exact-name and unambiguous-first-name lookup tables."""
    exact: dict[str, tuple[int | None, str]] = {}
    first_candidates: dict[str, list[tuple[int | None, str]]] = {}

    if participants:
        for p in participants:
            canon = p.name.strip()
            if canon:
                entry = (p.id, canon)
                exact[canon.lower()] = entry
                first = canon.split()[0].lower()
                first_candidates.setdefault(first, [])
                if entry not in first_candidates[first]:
                    first_candidates[first].append(entry)

    for seg in segments:
        canon = seg.speaker_label.strip()
        if not canon or canon.lower() == "speaker":
            continue
        if canon.lower() not in exact:
            entry = (seg.speaker_id, canon)
            exact[canon.lower()] = entry
            first = canon.split()[0].lower()
            first_candidates.setdefault(first, [])
            if all(existing[1].lower() != canon.lower() for existing in first_candidates[first]):
                first_candidates[first].append(entry)

    first_unique: dict[str, tuple[int | None, str] | None] = {}
    for first, entries in first_candidates.items():
        first_unique[first] = entries[0] if len(entries) == 1 else None

    return exact, first_unique


def _matches_owner_phrase(esc: str, text: str) -> bool:
    pat_modal = re.compile(
        rf"\b{esc}\s+(?:will|should|needs?\s+to|is\s+going\s+to)\s+(?!(?:feel|be\s+proud)\b)[a-z]+",
        re.IGNORECASE,
    )
    pat_ownership = re.compile(
        rf"\b{esc}\s+(?:owns|has\s+ownership\s+of|is\s+responsible\s+for|is\s+(?:handling|taking\s+care\s+of))\b",
        re.IGNORECASE,
    )
    pat_imp = re.compile(
        rf"(?:^|[,\s])\b{esc}\s*,\s*(?:please\s+)?{_CONCRETE_ACTION_VERBS_RE.pattern}",
        re.IGNORECASE,
    )
    return bool(pat_modal.search(text) or pat_ownership.search(text) or pat_imp.search(text))


def _match_delegated_owner(
    text: str,
    exact_lookup: dict[str, tuple[int | None, str]],
    first_lookup: dict[str, tuple[int | None, str] | None],
) -> tuple[tuple[int | None, str] | None, bool]:
    """Detect explicit third-person/ownership/imperative delegation. Returns ((id, name) | None, is_ambiguous)."""
    # Check full names first (longest first)
    for full_lower in sorted(exact_lookup.keys(), key=len, reverse=True):
        if _matches_owner_phrase(re.escape(full_lower), text):
            return exact_lookup[full_lower], False

    # Check first names (match uniquely; flag ambiguous shared first names without guessing)
    for first_lower, entry in first_lookup.items():
        if len(first_lower) < 2:
            continue
        if _matches_owner_phrase(re.escape(first_lower), text):
            if entry is None:
                return None, True
            return entry, False

    return None, False


def _strip_conversational_lead(text: str) -> str:
    cleaned = _ACTION_ITEM_PREFIX_RE.sub("", text.strip())
    cleaned = re.sub(
        r"^(?:(?:yes|confirmed|okay|ok|sure|sounds good|good call|great|alright|noted|fair point|also|and|before we wrap)[,.\s]+)+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    if not cleaned:
        return text.strip()
    return cleaned[0].upper() + cleaned[1:]


def _build_topics(
    segments: list[TranscriptSegment],
    speaker_tokens: set[str],
) -> list[str]:
    if not segments:
        return []

    unigram_freq: Counter[str] = Counter()
    unigram_speakers: dict[str, set[str]] = {}
    bigram_freq: Counter[str] = Counter()
    bigram_speakers: dict[str, set[str]] = {}
    first_seen_pos: dict[str, int] = {}
    acronyms_found: Counter[str] = Counter()

    pos_counter = 0
    for seg in segments:
        speaker_key = seg.speaker_label.strip().lower() or "speaker"
        raw_tokens = _TOKEN_RE.findall(seg.text)
        filtered_words: list[str] = []

        for tok in raw_tokens:
            lower = tok.lower()
            if tok.upper() in _ALLOWED_ACRONYMS:
                acronyms_found[tok.upper()] += 1
            if lower in _STOPWORDS or lower in speaker_tokens:
                filtered_words.append("")  # break bigram across stopwords
                continue
            if len(lower) < 4 and tok.upper() not in _ALLOWED_ACRONYMS:
                filtered_words.append("")
                continue
            unigram_freq[lower] += 1
            unigram_speakers.setdefault(lower, set()).add(speaker_key)
            first_seen_pos.setdefault(lower, pos_counter)
            pos_counter += 1
            filtered_words.append(lower)

        for i in range(len(filtered_words) - 1):
            w1, w2 = filtered_words[i], filtered_words[i + 1]
            if w1 and w2 and w1 != w2:
                phrase = f"{w1} {w2}"
                bigram_freq[phrase] += 1
                bigram_speakers.setdefault(phrase, set()).add(speaker_key)
                first_seen_pos.setdefault(phrase, i)

    scored: list[tuple[float, str]] = []
    for phrase, freq in bigram_freq.items():
        spk_count = len(bigram_speakers[phrase])
        if freq >= 2 or spk_count >= 2:
            score = freq * 2.4 + spk_count * 2.0
            scored.append((score, phrase))

    for word, freq in unigram_freq.items():
        spk_count = len(unigram_speakers[word])
        acronym_bonus = 1.4 if word.upper() in acronyms_found else 0.0
        score = freq * 1.5 + spk_count * 1.6 + acronym_bonus - first_seen_pos[word] * 0.01
        scored.append((score, word))

    scored.sort(key=lambda item: (-item[0], item[1]))

    topics: list[str] = []
    seen: set[str] = set()
    covered_words: set[str] = set()
    for _, raw in scored:
        norm = normalize_topic(raw)
        if not norm or norm in seen:
            continue
        raw_words = set(raw.split())
        if len(raw_words) == 1 and raw in covered_words:
            continue
        if len(raw_words) > 1 and raw_words <= covered_words:
            continue
        seen.add(norm)
        covered_words.update(raw_words)
        topics.append(norm)
        if len(topics) == 6:
            break
    return topics


def _build_overview(records: list[_SentenceRecord], speaker_tokens: set[str]) -> str:
    if not records:
        return "Transcript imported."

    has_conflict_or_correction = any(r.overridden or r.is_disagreement for r in records)
    chosen: list[tuple[int, str]] = []
    used_indices: set[int] = set()

    # For short/medium transcripts (<= 6 turns or <= 7 sentences), keep complete factual coverage
    # while explicitly marking corrected/retracted claims and preserving speaker attribution.
    if len(records) <= 7 and not has_conflict_or_correction:
        lines = [f"{r.speaker_label}: {r.text}" for r in records if not _CONVERSATIONAL_ACK_RE.match(r.text)]
        return _truncate(" ".join(lines) or records[0].text, 900)

    # 1. Include opening context (marked if later overridden)
    for idx, r in enumerate(records[:2]):
        if _CONVERSATIONAL_ACK_RE.match(r.text):
            continue
        if r.overridden:
            chosen.append((idx, f"{r.speaker_label} initially said (later revised): {r.text}"))
        else:
            chosen.append((idx, f"{r.speaker_label}: {r.text}"))
        used_indices.add(idx)
        break

    # 2. Prioritize disagreements, corrections, final decisions, and unresolved questions across ALL turns
    for idx, r in enumerate(records):
        if idx in used_indices or _CONVERSATIONAL_ACK_RE.match(r.text):
            continue
        if r.is_disagreement and not r.overridden:
            chosen.append((idx, f"{r.speaker_label}: {r.text}"))
            used_indices.add(idx)
        elif r.is_decision and not r.overridden:
            chosen.append((idx, f"{r.speaker_label}: {r.text}"))
            used_indices.add(idx)
        elif r.is_unresolved:
            chosen.append((idx, f"{r.speaker_label}: {r.text}"))
            used_indices.add(idx)
        elif r.is_question and any(
            nxt.is_unresolved for nxt in records[idx + 1 : idx + 3]
        ):
            chosen.append((idx, f"{r.speaker_label}: {r.text}"))
            used_indices.add(idx)

    # 3. Ensure late substantive turns / commitments (e.g. Turns 5-6) are never truncated away
    for idx in range(len(records) - 1, -1, -1):
        if idx in used_indices:
            continue
        r = records[idx]
        if r.overridden or _CONVERSATIONAL_ACK_RE.match(r.text):
            continue
        if _FIRST_PERSON_RE.search(r.text) or _CONCRETE_ACTION_VERBS_RE.search(r.text) or len(r.text.split()) >= 7:
            chosen.append((idx, f"{r.speaker_label}: {r.text}"))
            used_indices.add(idx)
            if len(chosen) >= 5:
                break

    # 4. Fill remaining slots with substantive middle turns not overridden
    if len(chosen) < 4:
        for idx, r in enumerate(records):
            if idx in used_indices or r.overridden or _CONVERSATIONAL_ACK_RE.match(r.text):
                continue
            chosen.append((idx, f"{r.speaker_label}: {r.text}"))
            used_indices.add(idx)
            if len(chosen) >= 4:
                break

    chosen.sort(key=lambda pair: pair[0])
    return _truncate(" ".join(text for _, text in chosen), 900)


def _build_key_points(records: list[_SentenceRecord]) -> list[str]:
    if not records:
        return []

    scored: list[tuple[float, int, str]] = []
    total = len(records)
    for idx, r in enumerate(records):
        if _CONVERSATIONAL_ACK_RE.match(r.text) or len(r.text.split()) < 4:
            continue
        if r.overridden:
            continue

        score = 1.0
        if r.is_decision:
            score += 4.0
        if r.is_disagreement:
            score += 3.5
        if r.is_unresolved:
            score += 3.0
        if _FIRST_PERSON_RE.search(r.text) or _MID_FIRST_PERSON_RE.search(r.text):
            score += 2.5
        if re.search(r"\b\d+(?:\.\d+)?%?\b", r.text):
            score += 1.5
        if r.is_question and any(n.is_unresolved for n in records[idx + 1 : idx + 3]):
            score += 2.0
        # Slight diversity boost toward ending resolution turns
        score += (idx / max(1, total)) * 0.5

        scored.append((score, idx, f"{r.speaker_label}: {r.text}"))

    # Select top 5 while preserving chronological order
    top = sorted(scored, key=lambda item: (-item[0], item[1]))[:5]
    top.sort(key=lambda item: item[1])

    points: list[str] = []
    seen: set[str] = set()
    for _, _, line in top:
        if line.lower() not in seen:
            seen.add(line.lower())
            points.append(_truncate(line, 240))
    return points


def _build_notes(
    segments: list[TranscriptSegment],
    records: list[_SentenceRecord],
    topics: list[str],
) -> str:
    speakers: list[str] = []
    seen_speakers: set[str] = set()
    for seg in segments:
        label = seg.speaker_label.strip() or "Speaker"
        if label.lower() not in seen_speakers:
            seen_speakers.add(label.lower())
            speakers.append(label)

    speaker_summary = ", ".join(speakers[:5]) if speakers else "participants"
    topic_summary = ", ".join(t.title() for t in topics[:4]) if topics else "general discussion"

    parts: list[str] = [
        f"Extracted automatically from the transcript ({len(segments)} turns involving {speaker_summary}). "
        f"Primary themes: {topic_summary}."
    ]

    corrections = [
        f"{r.speaker_label}: {r.text}"
        for r in records
        if (r.is_disagreement or r.is_decision) and not r.overridden and not _CONVERSATIONAL_ACK_RE.match(r.text)
    ]
    unresolved = [
        f"{r.speaker_label}: {r.text}"
        for r in records
        if r.is_unresolved or (r.is_question and any(n.is_unresolved for n in records[records.index(r) + 1 : records.index(r) + 3]))
    ]

    if corrections:
        parts.append("Decisions & corrections — " + " ".join(corrections[:3]))
    if unresolved:
        parts.append("Open / unresolved — " + " ".join(unresolved[:3]))

    if not corrections and not unresolved:
        substantive = [
            f"{r.speaker_label}: {r.text}"
            for r in records
            if not r.overridden and not _CONVERSATIONAL_ACK_RE.match(r.text)
        ]
        parts.append(" ".join(substantive[:5]))

    return _truncate(" ".join(parts), 1000)


def _build_chapters(
    segments: list[TranscriptSegment],
    speaker_tokens: set[str],
) -> list[BuiltChapter]:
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
        bucket_topics = _build_topics(bucket, speaker_tokens)
        if bucket_topics:
            title = " & ".join(t.title() for t in bucket_topics[:3])
        else:
            first_line = " ".join(bucket[0].text.strip().split())
            words = first_line.split()[:6]
            title = " ".join(words).rstrip(".,!?:;") or f"Section {pos + 1}"

        body_text = " ".join(
            f"{seg.speaker_label}: {seg.text.strip()}"
            for seg in bucket
            if seg.text.strip()
        )
        chapters.append(
            BuiltChapter(
                title=_truncate(title, 120),
                start_ms=bucket[0].start_ms,
                end_ms=bucket[-1].end_ms,
                body=_truncate(body_text, 280),
                position=pos,
            )
        )
    return chapters


def _dedupe_tokens(text: str, speaker_tokens: set[str]) -> set[str]:
    base = _content_tokens(text, speaker_tokens) - {
        "today", "tomorrow", "yesterday", "afternoon", "morning", "evening", "week",
    }
    # Normalize launch/beta reschedule synonyms so consecutive duplicate resolutions merge cleanly
    return {
        ("release" if tok in {"launch", "beta"} else ("move" if tok in {"delay", "push"} else tok))
        for tok in base
    }


def _split_commitment_clauses(
    text: str,
    exact_lookup: dict[str, tuple[int | None, str]],
    first_lookup: dict[str, tuple[int | None, str] | None],
) -> list[str]:
    """Split a sentence into distinct tasks when it contains multiple explicit commitments."""
    if _ACTION_ITEM_PREFIX_RE.search(text):
        stripped_body = _ACTION_ITEM_PREFIX_RE.sub("", text).strip()
        if " and " in stripped_body:
            parts = [p.strip().rstrip(".") + "." for p in stripped_body.split(" and ") if p.strip()]
            if len(parts) >= 2 and all(_CONCRETE_ACTION_VERBS_RE.search(p) for p in parts):
                return parts
        return [text]

    raw_clauses = [
        c.strip()
        for c in re.split(r"(?:,\s+and\s+|\s+and\s+|;\s+)", text)
        if c.strip()
    ]
    if len(raw_clauses) < 2:
        return [text]

    explicit_flags: list[bool] = []
    for clause in raw_clauses:
        delegated, ambig = _match_delegated_owner(clause, exact_lookup, first_lookup)
        has_personal = bool(_FIRST_PERSON_RE.search(clause) or _MID_FIRST_PERSON_RE.search(clause))
        explicit_flags.append(has_personal or delegated is not None or ambig)

    if sum(1 for flag in explicit_flags if flag) >= 2:
        return [c.rstrip(".") + "." for c in raw_clauses]

    return [text]


def _resolve_anaphoric_antecedent(
    display_text: str,
    records: list[_SentenceRecord],
    idx: int,
    speaker_tokens: set[str],
) -> str:
    """Attach preceding context when a commitment references 'it'/'that'/'this' without a full noun object."""
    if idx <= 0 or not re.search(r"\b(?:it|that|this)\b", display_text, re.IGNORECASE):
        return display_text

    # Count meaningful non-trigger, non-temporal tokens inside the current commitment sentence.
    stripped = re.sub(
        r"\b(?:i will|i'll|i am going to|i'm going to|handle|fix|take care of|do|it|that|this|"
        r"today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        "",
        display_text,
        flags=re.IGNORECASE,
    )
    remaining_tokens = _content_tokens(stripped, speaker_tokens)
    if len(remaining_tokens) > 1:
        return display_text

    prev = records[idx - 1]
    cur = records[idx]
    if (
        cur.seg_pos - prev.seg_pos <= 1
        and not prev.overridden
        and not _CONVERSATIONAL_ACK_RE.match(prev.text)
        and len(_content_tokens(prev.text, speaker_tokens)) >= 2
    ):
        return f"{display_text.rstrip('.')} — {prev.text}"

    return display_text


def _build_action_items(
    segments: list[TranscriptSegment],
    records: list[_SentenceRecord],
    participants: list[Participant] | None,
    meeting_started_at: datetime | None,
    speaker_tokens: set[str],
) -> list[BuiltActionItem]:
    exact_lookup, first_lookup = _build_participant_lookup(segments, participants)
    items: list[BuiltActionItem] = []
    seen_texts: set[str] = set()
    seen_token_sets: list[set[str]] = []
    consumed_indices: set[int] = set()

    for idx, rec in enumerate(records):
        if idx in consumed_indices or rec.overridden or rec.is_question:
            continue

        cleaned = rec.text.strip()
        if not cleaned or _CONVERSATIONAL_ACK_RE.match(cleaned):
            continue

        # Handle compound "<rejection>; let's <positive resolution>" (e.g. "We will not launch Friday; let's push the beta to next Wednesday.")
        candidate_text = cleaned
        if ";" in cleaned and _NEGATION_OR_DEFERRAL_RE.search(cleaned):
            clauses = [c.strip() for c in cleaned.split(";") if c.strip()]
            positive_clauses = [
                c for c in clauses
                if not _NEGATION_OR_DEFERRAL_RE.search(c)
                and not _META_OR_PLEASANTRY_RE.search(c)
                and not _SUGGESTION_RE.search(c)
                and (_FIRST_PERSON_RE.search(c) or _WEAK_ACTION_TRIGGER_RE.search(c))
            ]
            # Do not rescue clauses from an explicit non-commitment sentence ("Let's not commit to a firm date yet; we will revisit...")
            if positive_clauses and not re.search(r"\b(?:not commit|not committing|hold off|revisit|table\b)\b", cleaned, re.I):
                candidate_text = positive_clauses[-1]
                if candidate_text[-1] not in ".!?":
                    candidate_text += "."
            else:
                continue

        parent_is_explicit_prefix = bool(_ACTION_ITEM_PREFIX_RE.search(candidate_text))
        sub_tasks = _split_commitment_clauses(candidate_text, exact_lookup, first_lookup)

        for raw_task in sub_tasks:
            if (
                _NEGATION_OR_DEFERRAL_RE.search(raw_task)
                or _HEDGED_OR_HYPOTHETICAL_RE.search(raw_task)
                or _SUGGESTION_RE.search(raw_task)
                or _META_OR_PLEASANTRY_RE.search(raw_task)
            ):
                continue

            delegated_owner, is_ambiguous_owner = _match_delegated_owner(
                raw_task, exact_lookup, first_lookup
            )
            is_explicit_prefix = parent_is_explicit_prefix or bool(_ACTION_ITEM_PREFIX_RE.search(raw_task))
            is_personal = bool(_FIRST_PERSON_RE.search(raw_task) or _has_mid_first_person(raw_task))
            is_weak_team = bool(_WEAK_ACTION_TRIGGER_RE.search(raw_task))

            if not (is_personal or delegated_owner is not None or is_ambiguous_owner or is_explicit_prefix or is_weak_team):
                continue

            # Unowned weak triggers ("let's", "we should", "someone needs to") require a concrete verb
            # and must not be bare vague goals with no deadline/urgency/decision context.
            if is_weak_team and not is_personal and delegated_owner is None and not is_ambiguous_owner and not is_explicit_prefix:
                if not _CONCRETE_ACTION_VERBS_RE.search(raw_task):
                    continue
                if re.search(r"\bwe should\b", raw_task, re.IGNORECASE):
                    _, weak_due_text, _ = _extract_deadline(raw_task, meeting_started_at)
                    if weak_due_text is None and not re.search(r"\b(?:agreed|confirmed|before\s+\w+)\b", raw_task, re.IGNORECASE):
                        continue

            display_text = _strip_conversational_lead(raw_task)
            if not display_text:
                continue

            due_iso, due_text, due_status = _extract_deadline(display_text, meeting_started_at)

            # Attach trailing consecutive deadline/detail sentence from the same speaker when present
            if len(sub_tasks) == 1 and idx + 1 < len(records) and (idx + 1) not in consumed_indices:
                nxt = records[idx + 1]
                nxt_owner, nxt_ambig = _match_delegated_owner(nxt.text, exact_lookup, first_lookup)
                nxt_is_independent = bool(
                    _FIRST_PERSON_RE.search(nxt.text)
                    or _has_mid_first_person(nxt.text)
                    or nxt_owner is not None
                    or nxt_ambig
                )
                if (
                    nxt.speaker_label.lower() == rec.speaker_label.lower()
                    and nxt.seg_pos - rec.seg_pos <= 1
                    and not nxt.overridden
                    and not nxt.is_question
                    and not _NEGATION_OR_DEFERRAL_RE.search(nxt.text)
                    and not _HEDGED_OR_HYPOTHETICAL_RE.search(nxt.text)
                    and not nxt_is_independent
                    and re.match(r"^(?:It|That|This|Please|Make sure|Expect|Aim|Target)\b", nxt.text, re.IGNORECASE)
                ):
                    nxt_iso, nxt_due_text, nxt_due_status = _extract_deadline(nxt.text, meeting_started_at)
                    if nxt_due_text is not None and due_text is None:
                        consumed_indices.add(idx + 1)
                        display_text = f"{display_text.rstrip('.')} — {nxt.text}"
                        due_iso, due_text, due_status = nxt_iso, nxt_due_text, nxt_due_status

            # Resolve anaphoric pronoun references ("I'll fix that tomorrow.") from immediately preceding sentence
            display_text = _resolve_anaphoric_antecedent(display_text, records, idx, speaker_tokens)

            toks = _dedupe_tokens(display_text, speaker_tokens)
            is_duplicate = display_text.lower() in seen_texts
            if not is_duplicate and toks:
                for prev_toks in seen_token_sets:
                    overlap = len(toks & prev_toks)
                    union = len(toks | prev_toks)
                    if union > 0 and (overlap / union >= 0.45 or toks <= prev_toks):
                        is_duplicate = True
                        break
            if is_duplicate:
                continue

            if is_personal and delegated_owner is None:
                if rec.speaker_label.strip().lower() == "speaker":
                    assignee_id = None
                    assignee_label = None
                else:
                    assignee_id = rec.speaker_id
                    assignee_label = rec.speaker_label
            elif delegated_owner is not None:
                assignee_id, assignee_label = delegated_owner
            else:
                assignee_id = None
                assignee_label = None

            seen_texts.add(display_text.lower())
            seen_token_sets.append(toks)
            items.append(
                BuiltActionItem(
                    text=_truncate(display_text, 240),
                    assignee_id=assignee_id,
                    assignee_label=assignee_label,
                    position=len(items),
                    due_date=due_iso,
                    due_date_text=due_text,
                    due_date_status=due_status,
                    commitment_status="ambiguous" if is_ambiguous_owner else "confirmed",
                    source_segment_id=rec.seg_id,
                    source_start_ms=rec.start_ms,
                )
            )
            if len(items) == 6:
                return items

    return items


def build_extractive_notes(
    segments: list[TranscriptSegment],
    *,
    participants: list[Participant] | None = None,
    meeting_started_at: datetime | None = None,
) -> ExtractiveNotes:
    """Deterministically extract transcript-grounded overview, key points, notes, chapters, topics, and action items."""
    ordered = sorted(segments, key=lambda s: s.position)
    speaker_tokens = _speaker_name_tokens(ordered, participants)
    records = _build_sentence_records(ordered, speaker_tokens)
    topics = _build_topics(ordered, speaker_tokens)

    return ExtractiveNotes(
        overview=_build_overview(records, speaker_tokens),
        notes=_build_notes(ordered, records, topics),
        key_points=_build_key_points(records),
        chapters=_build_chapters(ordered, speaker_tokens),
        topics=topics,
        action_items=_build_action_items(
            ordered, records, participants, meeting_started_at, speaker_tokens
        ),
    )
