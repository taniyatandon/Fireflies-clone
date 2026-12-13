import json

from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select

from app.models.meeting import (
    ActionItem,
    Chapter,
    Meeting,
    Participant,
    Summary,
    SummaryPoint,
    Topic,
    TranscriptSegment,
)
from app.seed import seed_database


def _active_segment_id(segments: list[dict], playhead_ms: int) -> int | None:
    """Reference half-open interval [start_ms, end_ms) lookup matching frontend binary search."""
    lo, hi = 0, len(segments) - 1
    candidate = None
    while lo <= hi:
        mid = (lo + hi) // 2
        if segments[mid]["start_ms"] <= playhead_ms:
            candidate = segments[mid]
            lo = mid + 1
        else:
            hi = mid - 1
    if candidate is not None and playhead_ms < candidate["end_ms"]:
        return candidate["id"]
    return None


def test_database_tables_and_seed_idempotency(test_db_session_factory) -> None:
    TestingSessionLocal, test_engine = test_db_session_factory
    inspector = inspect(test_engine)
    tables = set(inspector.get_table_names())
    expected_tables = {
        "users",
        "channels",
        "meetings",
        "participants",
        "transcript_segments",
        "summaries",
        "summary_points",
        "chapters",
        "topics",
        "action_items",
    }
    assert expected_tables.issubset(tables)

    with TestingSessionLocal() as db:
        # Calling seed_database again must not duplicate records.
        seeded_again = seed_database(db)
        assert seeded_again is False
        assert db.scalar(select(func.count(Meeting.id))) == 6
        meetings = db.scalars(select(Meeting)).all()
        for meeting in meetings:
            assert 3 <= len(meeting.participants) <= 5
            assert 30 <= len(meeting.segments) <= 70
            assert meeting.summary is not None
            assert meeting.summary.source == "curated"
            assert 3 <= len(meeting.chapters) <= 5
            assert 4 <= len(meeting.topics) <= 6
            assert 1 <= len(meeting.action_items) <= 6


def test_meta_and_meeting_detail_gap_and_final_cue(client: TestClient) -> None:
    me_res = client.get("/api/me")
    assert me_res.status_code == 200
    assert me_res.json()["name"] == "Alex Morgan"

    channels_res = client.get("/api/channels")
    assert channels_res.status_code == 200
    assert len(channels_res.json()) == 5

    list_res = client.get("/api/meetings")
    assert list_res.status_code == 200
    meetings = list_res.json()
    assert len(meetings) == 6

    roadmap = next(m for m in meetings if m["title"] == "Q1 roadmap review")
    detail_res = client.get(f"/api/meetings/{roadmap['id']}")
    assert detail_res.status_code == 200
    detail = detail_res.json()

    assert detail["summary"]["source"] == "curated"
    assert len(detail["key_points"]) >= 3
    assert len(detail["chapters"]) >= 3
    assert len(detail["topics"]) >= 4
    assert len(detail["action_items"]) >= 3
    assert any(item["assignee_id"] is None and item["display_assignee"] is None for item in detail["action_items"])

    segments = detail["segments"]
    assert segments[-1]["end_ms"] == 2_700_000
    assert detail["duration_seconds"] == 2700

    # Verify gap [960_000, 1_020_000) returns no active segment, and final cue boundaries behave cleanly.
    assert _active_segment_id(segments, 960_000) is None
    assert _active_segment_id(segments, 990_000) is None
    assert _active_segment_id(segments, 1_020_000) == segments[14]["id"]
    assert _active_segment_id(segments, 2_699_999) == segments[-1]["id"]
    assert _active_segment_id(segments, 2_700_000) is None


def test_combined_filters_and_search(client: TestClient) -> None:
    # Combined AND filters
    res = client.get(
        "/api/meetings",
        params={
            "q": "beta",
            "participant": "Priya Shah",
            "date": "7d",
            "duration": "30-60",
            "hosted": "me",
        },
    )
    assert res.status_code == 200
    rows = res.json()
    assert len(rows) == 1
    assert rows[0]["title"] == "Q1 roadmap review"

    # Shared with me filter returns meetings hosted by Priya and Jordan
    shared_res = client.get("/api/meetings", params={"hosted": "shared"})
    assert shared_res.status_code == 200
    shared_titles = {m["title"] for m in shared_res.json()}
    assert shared_titles == {"Reliability standup", "Weekly 1:1"}

    # Sort oldest vs newest
    oldest_res = client.get("/api/meetings", params={"sort": "oldest"})
    assert oldest_res.status_code == 200
    assert oldest_res.json()[0]["title"] == "Advisory board excerpt"

    # Global search: title hit omits snippet, transcript hit includes snippet
    search_title = client.get("/api/search", params={"q": "Northstar"}).json()
    assert len(search_title) == 1
    assert search_title[0]["match_type"] == "title"
    assert search_title[0]["snippet"] is None

    search_transcript = client.get("/api/search", params={"q": "SOC2"}).json()
    assert len(search_transcript) == 1
    assert search_transcript[0]["match_type"] == "transcript"
    assert search_transcript[0]["snippet"]["start_ms"] > 0
    assert "SOC2" in search_transcript[0]["snippet"]["text"]

    assert client.get("/api/search", params={"q": "   "}).json() == []


def test_create_upload_regenerate_patch_and_delete(client: TestClient, test_db_session_factory) -> None:
    TestingSessionLocal, _ = test_db_session_factory

    # 1. Create plaintext meeting with matched and unmatched speakers
    create_res = client.post(
        "/api/meetings",
        json={
            "title": "Sprint sync",
            "channel_slug": "product",
            "source": "upload",
            "participants": ["Alex Morgan", "Priya Shah"],
            "transcript_format": "plaintext",
            "transcript": (
                "  alex morgan : We should lock beta scope today.\n"
                "Priya Shah: I will update the roadmap board.\n"
                "External Consultant: I'll send the audit notes tomorrow."
            ),
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    meeting_id = created["id"]

    assert created["summary"]["source"] == "extractive"
    assert created["duration_seconds"] == 24
    segs = created["segments"]
    assert segs[0]["speaker_id"] is not None
    assert segs[0]["speaker_label"] == "Alex Morgan"
    assert segs[1]["speaker_id"] is not None
    assert segs[2]["speaker_id"] is None
    assert segs[2]["speaker_label"] == "External Consultant"

    # Regenerate succeeds on extractive meeting
    regen_res = client.post(f"/api/meetings/{meeting_id}/regenerate")
    assert regen_res.status_code == 200
    assert regen_res.json()["summary"]["source"] == "extractive"
    assert len(regen_res.json()["summary"]["overview"]) > 0

    # Regenerate fails on curated meeting
    curated_id = client.get("/api/meetings").json()[0]["id"]
    for m in client.get("/api/meetings").json():
        if m["title"] == "Q1 roadmap review":
            curated_id = m["id"]
    curated_regen = client.post(f"/api/meetings/{curated_id}/regenerate")
    assert curated_regen.status_code == 400
    assert curated_regen.json()["detail"] == "This summary was written by hand."

    # 2. Upload VTT file
    vtt_bytes = b"""WEBVTT

00:00:00.000 --> 00:00:05.000
Alex Morgan: Let's review the release notes.

00:00:05.000 --> 00:00:12.500
Priya Shah: I will deploy staging tonight.
"""
    upload_res = client.post(
        "/api/meetings/upload",
        data={
            "title": "VTT Upload Test",
            "participants": json.dumps(["Alex Morgan", "Priya Shah"]),
        },
        files={"file": ("sync.vtt", vtt_bytes, "text/vtt")},
    )
    assert upload_res.status_code == 201
    vtt_detail = upload_res.json()
    assert vtt_detail["segments"][-1]["end_ms"] == 12500
    assert vtt_detail["duration_seconds"] == 13

    # Upload validation failures must not persist anything
    bad_upload = client.post(
        "/api/meetings/upload",
        data={"title": "Bad VTT"},
        files={"file": ("bad.vtt", b"WEBVTT\n\n1:2:3:4 --> 00:00:05.000\nOops\n", "text/vtt")},
    )
    assert bad_upload.status_code == 400
    assert 'Cue 1 has an invalid timestamp "1:2:3:4".' in bad_upload.json()["detail"]

    wrong_ext = client.post(
        "/api/meetings/upload",
        data={"title": "Bad Ext"},
        files={"file": ("audio.mp3", b"binary", "audio/mpeg")},
    )
    assert wrong_ext.status_code == 400
    assert wrong_ext.json()["detail"] == "Upload a .txt, .vtt, or .json transcript."

    # 3. Participant integrity: rename propagates, deleting speaker returns 409, deleting assignee-only participant nulls assignee_id
    priya = next(p for p in created["participants"] if p["name"] == "Priya Shah")
    alex = next(p for p in created["participants"] if p["name"] == "Alex Morgan")

    # Add an extra participant who has NO segments, assign an action item to them
    patch_add = client.patch(
        f"/api/meetings/{meeting_id}",
        json={
            "title": "Sprint sync renamed",
            "participants": [
                {"id": alex["id"], "name": "Alex M.", "email": None, "role": "host"},
                {"id": priya["id"], "name": "Priya Shah", "email": None, "role": "guest"},
                {"name": "Jordan Extra", "email": None, "role": "guest"},
            ],
        },
    )
    assert patch_add.status_code == 200
    patched = patch_add.json()
    assert patched["title"] == "Sprint sync renamed"
    assert patched["segments"][0]["speaker_label"] == "Alex M."

    jordan = next(p for p in patched["participants"] if p["name"] == "Jordan Extra")
    ai_res = client.post(
        f"/api/meetings/{meeting_id}/action-items",
        json={"text": "Review release checklist", "assignee_id": jordan["id"]},
    )
    assert ai_res.status_code == 201
    ai_id = ai_res.json()["id"]
    assert ai_res.json()["assignee_label"] == "Jordan Extra"

    # Attempt to remove Priya (who owns segment 1) -> 409 Conflict
    remove_speaker_res = client.patch(
        f"/api/meetings/{meeting_id}",
        json={
            "participants": [
                {"id": alex["id"], "name": "Alex M.", "email": None, "role": "host"},
                {"id": jordan["id"], "name": "Jordan Extra", "email": None, "role": "guest"},
            ]
        },
    )
    assert remove_speaker_res.status_code == 409

    # Remove Jordan (assignee-only, no segments) -> succeeds, assignee_id becomes None, assignee_label preserved
    remove_extra_res = client.patch(
        f"/api/meetings/{meeting_id}",
        json={
            "participants": [
                {"id": alex["id"], "name": "Alex M.", "email": None, "role": "host"},
                {"id": priya["id"], "name": "Priya Shah", "email": None, "role": "guest"},
            ]
        },
    )
    assert remove_extra_res.status_code == 200
    extra_item = next(i for i in remove_extra_res.json()["action_items"] if i["id"] == ai_id)
    assert extra_item["assignee_id"] is None
    assert extra_item["assignee_label"] == "Jordan Extra"

    # 4. Action item CRUD: unmatched label, complete, edit, delete
    unmatched_res = client.post(
        f"/api/meetings/{meeting_id}/action-items",
        json={"text": "Book conference room", "assignee_label": "Facilities"},
    )
    assert unmatched_res.status_code == 201
    unmatched = unmatched_res.json()
    assert unmatched["assignee_id"] is None
    assert unmatched["display_assignee"] == "Facilities"

    patch_ai = client.patch(
        f"/api/action-items/{unmatched['id']}",
        json={"text": "Book main auditorium", "completed": True},
    )
    assert patch_ai.status_code == 200
    assert patch_ai.json()["completed"] is True
    assert patch_ai.json()["completed_at"] is not None
    assert patch_ai.json()["text"] == "Book main auditorium"

    del_ai = client.delete(f"/api/action-items/{unmatched['id']}")
    assert del_ai.status_code == 200

    # 5. Export Markdown & TXT
    md_res = client.get(f"/api/meetings/{meeting_id}/export", params={"format": "md"})
    assert md_res.status_code == 200
    assert "# Sprint sync renamed" in md_res.text
    assert "Review release checklist" in md_res.text

    txt_res = client.get(f"/api/meetings/{meeting_id}/export", params={"format": "txt"})
    assert txt_res.status_code == 200
    assert "Sprint sync renamed" in txt_res.text

    bad_export = client.get(f"/api/meetings/{meeting_id}/export", params={"format": "pdf"})
    assert bad_export.status_code == 400

    # 6. Delete meeting & verify cascade removal across all child tables
    del_meeting = client.delete(f"/api/meetings/{meeting_id}")
    assert del_meeting.status_code == 200
    assert client.get(f"/api/meetings/{meeting_id}").status_code == 404

    with TestingSessionLocal() as db:
        for model in (Participant, TranscriptSegment, Summary, SummaryPoint, Chapter, Topic, ActionItem):
            remaining = db.scalar(select(func.count(model.id)).where(model.meeting_id == meeting_id))
            assert remaining == 0


def test_json_upload_oversize_and_error_edge_cases(client: TestClient) -> None:
    # JSON upload with start/end seconds
    json_payload = json.dumps(
        [
            {"speaker": "Alex Morgan", "start": 0, "end": 4.5, "text": "Let's review the JSON upload."},
            {"speaker": "Guest", "start": 5.0, "end": 10.0, "text": "I will send the updated spec."},
        ]
    ).encode("utf-8")
    upload_json = client.post(
        "/api/meetings/upload",
        data={"title": "JSON Upload Meeting", "participants": "Alex Morgan"},
        files={"file": ("meeting.json", json_payload, "application/json")},
    )
    assert upload_json.status_code == 201
    uploaded = upload_json.json()
    assert uploaded["duration_seconds"] == 10
    assert uploaded["segments"][0]["speaker_id"] is not None
    assert uploaded["segments"][1]["speaker_id"] is None

    # Format vs extension mismatch
    mismatch = client.post(
        "/api/meetings/upload",
        data={"title": "Mismatch", "transcript_format": "vtt"},
        files={"file": ("meeting.json", json_payload, "application/json")},
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["detail"] == "The file extension does not match the transcript format."

    # Oversized > 2 MB upload
    oversized = b"Alex: " + (b"a" * 2_000_050)
    oversize_res = client.post(
        "/api/meetings/upload",
        data={"title": "Too Big"},
        files={"file": ("big.txt", oversized, "text/plain")},
    )
    assert oversize_res.status_code == 400
    assert oversize_res.json()["detail"] == "This transcript is larger than 2 MB."

    # 404 checks
    assert client.get("/api/meetings/999999").status_code == 404
    assert client.delete("/api/meetings/999999").status_code == 404
    assert client.patch("/api/action-items/999999", json={"completed": True}).status_code == 404
    assert client.delete("/api/action-items/999999").status_code == 404

    # Invalid filter params
    assert client.get("/api/meetings", params={"date": "invalid"}).status_code == 400
    assert client.get("/api/meetings", params={"duration": "invalid"}).status_code == 400
    assert client.get("/api/meetings", params={"hosted": "invalid"}).status_code == 400
    assert client.get("/api/meetings", params={"sort": "invalid"}).status_code == 400

    # Cross-meeting assignee_id must be rejected with 400
    other_meeting = next(m for m in client.get("/api/meetings").json() if m["title"] == "Q1 roadmap review")
    other_detail = client.get(f"/api/meetings/{other_meeting['id']}").json()
    foreign_participant_id = other_detail["participants"][0]["id"]

    cross_ai = client.post(
        f"/api/meetings/{uploaded['id']}/action-items",
        json={"text": "Cross meeting test", "assignee_id": foreign_participant_id},
    )
    assert cross_ai.status_code == 400

    # Unassign an action item cleanly via PATCH
    ai_id = uploaded["action_items"][0]["id"]
    unassign_res = client.patch(
        f"/api/action-items/{ai_id}",
        json={"assignee_id": None, "assignee_label": None},
    )
    assert unassign_res.status_code == 200
    assert unassign_res.json()["assignee_id"] is None
    assert unassign_res.json()["assignee_label"] is None
    assert unassign_res.json()["display_assignee"] is None

