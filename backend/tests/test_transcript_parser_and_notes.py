import json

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
    assert len(notes.action_items) == 3
    # Personal commitment assigns speaker_id & label; team commitment stays unassigned
    assert notes.action_items[0].assignee_id is None
    assert notes.action_items[0].assignee_label is None
    assert notes.action_items[1].assignee_id is None
    assert notes.action_items[1].assignee_label == "Guest Vendor"
