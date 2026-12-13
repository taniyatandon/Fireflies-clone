import json

from fastapi.testclient import TestClient
import pytest

from app.models.meeting import TranscriptSegment
from app.services.notes_builder import build_extractive_notes
from app.services.transcript_parser import (
    MAX_TRANSCRIPT_BYTES,
    TranscriptValidationError,
    infer_format_from_filename,
    parse_transcript,
)


def test_plaintext_without_timestamps_gets_8s_turns() -> None:
    raw = "Alex: Welcome everyone.\nPriya: I will share the metrics.\nWe should ship Friday."
    cues = parse_transcript(raw, "plaintext")
    assert len(cues) == 2
    assert cues[0].speaker_label == "Alex"
    assert cues[0].start_ms == 0
    assert cues[0].end_ms == 8000
    assert cues[1].speaker_label == "Priya"
    assert cues[1].start_ms == 8000
    assert cues[1].end_ms == 16000
    assert "We should ship Friday." in cues[1].text


def test_plaintext_with_timestamps_and_gap() -> None:
    raw = "[00:00] Alex: Hello team.\n[00:12] Priya: Let's begin.\n[00:30] Alex: Wrapping up."
    cues = parse_transcript(raw, "plaintext")
    assert [(c.start_ms, c.end_ms) for c in cues] == [
        (0, 12000),
        (12000, 30000),
        (30000, 38000),
    ]


def test_vtt_parsing_keeps_final_end_ms_and_gaps() -> None:
    vtt = """WEBVTT

00:00:01.000 --> 00:00:04.500
Alex: First point.

00:00:10.000 --> 00:00:15.250
<v Priya Shah>Second point after a gap.
"""
    cues = parse_transcript(vtt, "vtt")
    assert len(cues) == 2
    assert cues[0].speaker_label == "Alex"
    assert (cues[0].start_ms, cues[0].end_ms) == (1000, 4500)
    assert cues[1].speaker_label == "Priya Shah"
    assert (cues[1].start_ms, cues[1].end_ms) == (10000, 15250)


def test_json_seconds_and_milliseconds_conversion() -> None:
    raw_seconds = json.dumps(
        [
            {"speaker": "Alex", "start": 1.25, "end": 4.5, "text": "Hello"},
            {"start_ms": 4500, "end_ms": 9100, "text": "Unlabeled turn"},
        ]
    )
    cues = parse_transcript(raw_seconds, "json")
    assert cues[0].start_ms == 1250
    assert cues[0].end_ms == 4500
    assert cues[1].speaker_label == "Speaker"
    assert cues[1].end_ms == 9100


def test_parser_validation_errors() -> None:
    with pytest.raises(TranscriptValidationError, match="Transcript is empty."):
        parse_transcript("   \n  ", "plaintext")

    with pytest.raises(TranscriptValidationError, match="Transcript is empty."):
        parse_transcript("Just random words with no speaker or timestamp", "plaintext")

    with pytest.raises(TranscriptValidationError, match="This transcript is larger than 2 MB."):
        parse_transcript("Alex: hi", "plaintext", raw_byte_size=MAX_TRANSCRIPT_BYTES + 1)

    with pytest.raises(TranscriptValidationError, match="Upload a .txt, .vtt, or .json transcript."):
        infer_format_from_filename("meeting.docx")

    with pytest.raises(
        TranscriptValidationError, match="The file extension does not match the transcript format."
    ):
        infer_format_from_filename("meeting.vtt", "json")

    bad_vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nOne\n\n1:2:3:4 --> 00:00:05.000\nTwo\n"
    with pytest.raises(TranscriptValidationError, match='Cue 2 has an invalid timestamp "1:2:3:4".'):
        parse_transcript(bad_vtt, "vtt")

    overlap_json = json.dumps(
        [
            {"speaker": "A", "start_ms": 0, "end_ms": 5000, "text": "First"},
            {"speaker": "B", "start_ms": 4000, "end_ms": 8000, "text": "Overlaps"},
        ]
    )
    with pytest.raises(TranscriptValidationError, match="Cue 2 overlaps the previous cue."):
        parse_transcript(overlap_json, "json")


def test_extractive_notes_builder_heuristics() -> None:
    segments = [
        TranscriptSegment(
            meeting_id=1,
            speaker_id=10,
            speaker_label="Alex Morgan",
            start_ms=0,
            end_ms=8000,
            text="Let's align on the roadmap milestones today. Architecture choices matter.",
            position=0,
        ),
        TranscriptSegment(
            meeting_id=1,
            speaker_id=None,
            speaker_label="Guest Vendor",
            start_ms=8000,
            end_ms=16000,
            text="I will send the security questionnaire tomorrow morning.",
            position=1,
        ),
        TranscriptSegment(
            meeting_id=1,
            speaker_id=10,
            speaker_label="Alex Morgan",
            start_ms=16000,
            end_ms=24000,
            text="We should finalize pricing before beta launch.",
            position=2,
        ),
    ]
    notes = build_extractive_notes(segments)
    assert notes.overview
    assert notes.notes.startswith("Extracted automatically")
    assert len(notes.key_points) == 3
    assert len(notes.chapters) == 1
    assert notes.chapters[0].start_ms == 0
    assert len(notes.topics) > 0
    assert len(notes.action_items) == 2
    # Personal commitment assigns Guest Vendor label; team commitment stays unassigned; opener "Let's align" ignored
    assert notes.action_items[0].assignee_id is None
    assert notes.action_items[0].assignee_label == "Guest Vendor"
    assert notes.action_items[0].due_date is None
    assert notes.action_items[0].due_date_text == "tomorrow morning"
    assert notes.action_items[0].due_date_status == "unresolved"
    assert notes.action_items[1].assignee_id is None
    assert notes.action_items[1].assignee_label is None


def test_standalone_meeting_title_and_metadata_excluded_from_dialogue() -> None:
    raw = (
        "Quarterly Business Review\n"
        "Date: December 13, 2026\n"
        "Host: Priya\n"
        "Participants: Priya, Rahul, Emma\n\n"
        "Priya: Welcome everyone. Today we need to review our quarterly performance.\n"
        "Rahul: I will prepare the sales performance report by Monday.\n"
        "Priya: Rahul, you are responsible for the sales report.\n"
        "Emma: I will review the customer feedback and share the findings by Tuesday.\n"
        "Priya: I will send the revised quarterly presentation to the leadership team tomorrow.\n"
        "Rahul: We should consider expanding into a new market next quarter.\n"
        "Emma: I might help with the competitor research, but I need to confirm my availability first.\n"
        "Priya: Let's finalize the budget after reviewing the sales report.\n"
        "Rahul: I will also prepare the revenue forecast by Wednesday.\n"
        "Emma: I will share the customer retention analysis before the next review.\n"
        "Priya: Thanks everyone. We will discuss the results in our next meeting.\n"
    )
    cues = parse_transcript(raw, "plaintext", meeting_title="Quarterly Business Review")
    assert len(cues) == 11
    assert [c.speaker_label for c in cues] == [
        "Priya",
        "Rahul",
        "Priya",
        "Emma",
        "Priya",
        "Rahul",
        "Emma",
        "Priya",
        "Rahul",
        "Emma",
        "Priya",
    ]
    assert all(c.speaker_label != "Speaker" for c in cues)
    assert all("Quarterly Business Review" not in c.text for c in cues)
    assert cues[0].start_ms == 0
    assert cues[-1].start_ms == 10 * 8000

    # Also skip a standalone title even without Date/Host metadata headers
    title_only = (
        "Quarterly Business Review\n\n"
        "Priya: Welcome everyone.\n"
        "Rahul: Ready to start.\n"
    )
    title_only_cues = parse_transcript(title_only, "plaintext")
    assert [(c.speaker_label, c.text) for c in title_only_cues] == [
        ("Priya", "Welcome everyone."),
        ("Rahul", "Ready to start."),
    ]


def test_legitimate_opening_dialogue_near_beginning_preserved() -> None:
    unlabeled_opener = (
        "Welcome everyone, thanks for joining today.\n"
        "Priya: Let's review the metrics first.\n"
        "Rahul: Sounds good.\n"
    )
    cues = parse_transcript(unlabeled_opener, "plaintext")
    assert [(c.speaker_label, c.text) for c in cues] == [
        ("Speaker", "Welcome everyone, thanks for joining today."),
        ("Priya", "Let's review the metrics first."),
        ("Rahul", "Sounds good."),
    ]

    timestamped_opener = (
        "[00:00] Welcome everyone.\n"
        "[00:08] Priya: Let's get started.\n"
    )
    ts_cues = parse_transcript(timestamped_opener, "plaintext")
    assert [(c.speaker_label, c.start_ms, c.text) for c in ts_cues] == [
        ("Speaker", 0, "Welcome everyone."),
        ("Priya", 8000, "Let's get started."),
    ]


def test_colon_speaker_and_role_annotated_speaker_headers() -> None:
    raw = (
        "Sarah: Good morning, everyone.\n"
        "Sarah Johnson (Host): Welcome to the architecture check-in.\n"
        "Priya Shah (Guest): Monitoring dashboards are green.\n"
    )
    cues = parse_transcript(raw, "plaintext")
    assert [(c.speaker_label, c.text) for c in cues] == [
        ("Sarah", "Good morning, everyone."),
        ("Sarah Johnson", "Welcome to the architecture check-in."),
        ("Priya Shah", "Monitoring dashboards are green."),
    ]


def test_standalone_speaker_name_with_multiline_dialogue() -> None:
    raw = (
        "Sarah Johnson\n"
        "Good morning, everyone.\n"
        "Let's begin with the project timeline.\n\n"
        "Michael Brown\n"
        "We are currently two weeks behind schedule.\n"
        "The API integration is taking longer than expected.\n"
    )
    cues = parse_transcript(raw, "plaintext")
    assert [(c.speaker_label, c.start_ms, c.end_ms, c.text) for c in cues] == [
        (
            "Sarah Johnson",
            0,
            8000,
            "Good morning, everyone. Let's begin with the project timeline.",
        ),
        (
            "Michael Brown",
            8000,
            16000,
            "We are currently two weeks behind schedule. The API integration is taking longer than expected.",
        ),
    ]


def test_timestamped_speaker_without_colon_and_bracketed_variants() -> None:
    unbracketed = (
        "00:00:03 Sarah Johnson\n"
        "Good morning, everyone. Let's begin with the project timeline.\n\n"
        "00:00:09 Michael Brown\n"
        "I can complete the remaining integration work by Friday.\n"
    )
    cues_unbracketed = parse_transcript(unbracketed, "plaintext")
    assert [(c.speaker_label, c.start_ms, c.end_ms, c.text) for c in cues_unbracketed] == [
        (
            "Sarah Johnson",
            3000,
            9000,
            "Good morning, everyone. Let's begin with the project timeline.",
        ),
        (
            "Michael Brown",
            9000,
            17000,
            "I can complete the remaining integration work by Friday.",
        ),
    ]

    bracketed = (
        "[00:00:03] Sarah Johnson\n"
        "Good morning, everyone.\n"
        "Please share timeline updates.\n"
        "[00:00:15] Emily Davis\n"
        "I'll review the integration and prepare the testing checklist by Monday.\n"
    )
    cues_bracketed = parse_transcript(bracketed, "plaintext")
    assert [(c.speaker_label, c.start_ms, c.end_ms, c.text) for c in cues_bracketed] == [
        ("Sarah Johnson", 3000, 15000, "Good morning, everyone. Please share timeline updates."),
        (
            "Emily Davis",
            15000,
            23000,
            "I'll review the integration and prepare the testing checklist by Monday.",
        ),
    ]

    with_colon = (
        "00:00:03 Sarah Johnson: Good morning.\n"
        "00:00:12 Michael Brown: Integration is on track.\n"
    )
    cues_colon = parse_transcript(with_colon, "plaintext")
    assert [(c.speaker_label, c.start_ms, c.end_ms, c.text) for c in cues_colon] == [
        ("Sarah Johnson", 3000, 12000, "Good morning."),
        ("Michael Brown", 12000, 20000, "Integration is on track."),
    ]


def test_srt_and_multiline_vtt_timestamp_cues_preserved() -> None:
    srt_in_plaintext = (
        "1\n"
        "00:00:03,000 --> 00:00:09,000\n"
        "Sarah Johnson: Good morning, everyone.\n\n"
        "2\n"
        "00:00:12,500 --> 00:00:19,000\n"
        "Michael Brown\n"
        "I can complete the remaining integration work by Friday.\n"
    )
    srt_cues = parse_transcript(srt_in_plaintext, "plaintext")
    assert [(c.speaker_label, c.start_ms, c.end_ms, c.text) for c in srt_cues] == [
        ("Sarah Johnson", 3000, 9000, "Good morning, everyone."),
        ("Michael Brown", 12500, 19000, "I can complete the remaining integration work by Friday."),
    ]

    vtt = """WEBVTT

00:00:03.000 --> 00:00:09.000
Sarah Johnson (Host): Good morning, everyone.

00:00:10.000 --> 00:00:16.500
Emily Davis
I'll review the integration and prepare the testing checklist by Monday.
"""
    vtt_cues = parse_transcript(vtt, "vtt")
    assert [(c.speaker_label, c.start_ms, c.end_ms, c.text) for c in vtt_cues] == [
        ("Sarah Johnson", 3000, 9000, "Good morning, everyone."),
        (
            "Emily Davis",
            10000,
            16500,
            "I'll review the integration and prepare the testing checklist by Monday.",
        ),
    ]


def test_mixed_format_transcript_and_metadata_headers() -> None:
    raw = (
        "Meeting Title: E-commerce Platform Launch Readiness\n"
        "Date: December 13, 2026\n"
        "Host: Sarah Johnson\n\n"
        "[00:00:03] Sarah Johnson\n"
        "Good morning, everyone. Let's start.\n"
        "00:00:09 Michael Brown: API integration is nearly ready.\n"
        "Emily Davis\n"
        "I'll prepare the checklist.\n"
        "Sarah Johnson (Host): Thanks everyone.\n"
    )
    cues = parse_transcript(raw, "plaintext", meeting_title="E-commerce Platform Launch Readiness")
    assert [(c.speaker_label, c.start_ms, c.text) for c in cues] == [
        ("Sarah Johnson", 3000, "Good morning, everyone. Let's start."),
        ("Michael Brown", 9000, "API integration is nearly ready."),
        ("Emily Davis", 17000, "I'll prepare the checklist."),
        ("Sarah Johnson", 25000, "Thanks everyone."),
    ]
    assert all("Meeting Title" not in c.speaker_label and "Meeting Title" not in c.text for c in cues)


def test_ambiguous_inputs_and_plain_paragraphs_preserve_safeguards() -> None:
    # Plain paragraphs with timestamps remain intact under generic Speaker without inventing names.
    plain_timestamped = (
        "[00:00] Today we reviewed latency metrics across checkout.\n"
        "The p95 response time improved after indexing.\n"
        "[00:15] Customer support shared updated FAQ drafts.\n"
    )
    plain_cues = parse_transcript(plain_timestamped, "plaintext")
    assert [(c.speaker_label, c.start_ms, c.text) for c in plain_cues] == [
        (
            "Speaker",
            0,
            "Today we reviewed latency metrics across checkout. The p95 response time improved after indexing.",
        ),
        ("Speaker", 15000, "Customer support shared updated FAQ drafts."),
    ]

    # Capitalized headings, greetings, non-role parentheticals, and title-like lines must NOT become speakers.
    ambiguous = (
        "Sarah: Let's inspect the numbers.\n"
        "Good Morning\n"
        "Budget Review (draft)\n"
        "Friday\n"
        "Everything looks stable.\n"
    )
    ambiguous_cues = parse_transcript(ambiguous, "plaintext")
    assert [(c.speaker_label, c.text) for c in ambiguous_cues] == [
        (
            "Sarah",
            "Let's inspect the numbers. Good Morning Budget Review (draft) Friday Everything looks stable.",
        ),
    ]

    # Multi-line unlabeled random prose without speakers or timestamps remains rejected.
    with pytest.raises(TranscriptValidationError, match="Transcript is empty."):
        parse_transcript("Meeting Agenda\nWe will review quarterly progress tomorrow.", "plaintext")


def test_action_item_fallback_never_assigns_speaker_and_supports_i_can() -> None:
    segments = [
        TranscriptSegment(
            meeting_id=1,
            speaker_id=None,
            speaker_label="Speaker",
            start_ms=0,
            end_ms=8000,
            text="I'll upload the meeting recording after this call.",
            position=0,
        ),
        TranscriptSegment(
            meeting_id=1,
            speaker_id=2,
            speaker_label="Michael Brown",
            start_ms=8000,
            end_ms=16000,
            text="Michael Brown I can complete the remaining integration work by Friday.",
            position=1,
        ),
        TranscriptSegment(
            meeting_id=1,
            speaker_id=3,
            speaker_label="Emily Davis",
            start_ms=16000,
            end_ms=24000,
            text="Let me know if I can help with customer outreach later.",
            position=2,
        ),
    ]
    notes = build_extractive_notes(segments)
    assert len(notes.action_items) == 2

    # Generic "Speaker" must remain unassigned rather than persisting "Speaker" as owner.
    assert notes.action_items[0].assignee_id is None
    assert notes.action_items[0].assignee_label is None

    # First-person "I can" commitment with leading name prefix must be extracted and assigned cleanly.
    assert "complete the remaining integration work by Friday" in notes.action_items[1].text
    assert notes.action_items[1].assignee_label == "Michael Brown"
    assert notes.action_items[1].due_date_text == "by Friday"


def test_zoom_style_project_planning_end_to_end_creates_clean_participants_and_actions(
    client: TestClient,
) -> None:
    transcript = (
        "00:00:03 Sarah Johnson\n"
        "Good morning, everyone. Let's begin with the project timeline.\n\n"
        "00:00:09 Michael Brown\n"
        "We are currently two weeks behind schedule because the API integration is taking longer than expected.\n\n"
        "00:00:22 Sarah Johnson\n"
        "When can we expect the integration to be completed?\n\n"
        "00:00:28 Michael Brown\n"
        "I can complete the remaining integration work by Friday.\n\n"
        "00:00:35 Emily Davis\n"
        "I'll review the integration and prepare the testing checklist by Monday.\n\n"
        "00:00:45 Sarah Johnson\n"
        "Great. We also need to discuss the budget. We have exceeded the initial estimate by approximately 8 percent.\n"
    )
    res = client.post(
        "/api/meetings",
        json={
            "title": "Project Planning Meeting",
            "started_at": "2026-12-13T14:39:00Z",
            "channel_slug": "uploads",
            "source": "upload",
            "participants": [],
            "transcript_format": "plaintext",
            "transcript": transcript,
        },
    )
    assert res.status_code == 201, res.text
    detail = res.json()

    assert [p["name"] for p in detail["participants"]] == [
        "Sarah Johnson",
        "Michael Brown",
        "Emily Davis",
    ]
    assert [s["speaker_label"] for s in detail["segments"]] == [
        "Sarah Johnson",
        "Michael Brown",
        "Sarah Johnson",
        "Michael Brown",
        "Emily Davis",
        "Sarah Johnson",
    ]
    assert [s["start_ms"] for s in detail["segments"]] == [3000, 9000, 22000, 28000, 35000, 45000]
    assert all("Speaker" != s["speaker_label"] for s in detail["segments"])

    actions = detail["action_items"]
    assert all(a["display_assignee"] != "Speaker" for a in actions)
    michael_task = next(a for a in actions if "integration work" in a["text"].lower())
    emily_task = next(a for a in actions if "testing checklist" in a["text"].lower())
    assert michael_task["display_assignee"] == "Michael Brown"
    assert michael_task["due_date_text"] == "by Friday"
    assert emily_task["display_assignee"] == "Emily Davis"
    assert emily_task["due_date_text"] == "by Monday"
