import json

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.meeting import Channel, Meeting, Participant, Summary, TranscriptSegment, User
from app.services.meeting_service import sync_missing_transcript_participants


def test_scenario_a_creator_did_not_attend_explicit_host_and_insights(client: TestClient) -> None:
    """Scenario A: Alex uploads a meeting he did not attend (Host: Priya; Participants: Priya, Rahul, Emma)."""
    transcript = (
        "Date: 2026-12-13\n"
        "Host: Priya\n"
        "Participants: Priya, Rahul, Emma\n"
        "Priya: Welcome everyone to the Q1 hiring sync.\n"
        "Rahul: I will publish the engineering interview rubric by Friday.\n"
        "Emma: I'll share the candidate pipeline report tomorrow.\n"
    )
    res = client.post(
        "/api/meetings",
        json={
            "title": "Q1 Hiring Sync",
            "started_at": "2026-12-13T09:00:00Z",
            "channel_slug": "product",
            "source": "upload",
            "participants": [],
            "transcript_format": "plaintext",
            "transcript": transcript,
        },
    )
    assert res.status_code == 201, res.text
    detail = res.json()

    # Creator is logged-in user (Alex Morgan), NOT host and NOT a participant
    assert detail["created_by"] == "Alex Morgan"
    assert detail["host_name"] == "Priya"
    assert detail["hosted_by_me"] is False
    assert [(p["name"], p["role"]) for p in detail["participants"]] == [
        ("Priya", "host"),
        ("Rahul", "guest"),
        ("Emma", "guest"),
    ]
    assert all("alex" not in p["name"].lower() for p in detail["participants"])

    # Metadata lines must NOT leak into segments or participants
    assert [s["speaker_label"] for s in detail["segments"]] == ["Priya", "Rahul", "Emma"]

    # Creator can access and regenerate all AI insights without being a participant
    assert detail["summary"]["source"] == "extractive"
    assert len(detail["summary"]["overview"]) > 0
    assert len(detail["key_points"]) >= 1
    assert len(detail["topics"]) >= 1
    assert len(detail["chapters"]) >= 1
    assert len(detail["action_items"]) == 2

    regen = client.post(f"/api/meetings/{detail['id']}/regenerate")
    assert regen.status_code == 200
    assert regen.json()["created_by"] == "Alex Morgan"
    assert regen.json()["host_name"] == "Priya"
    assert len(regen.json()["summary"]["overview"]) > 0


def test_scenario_b_missing_host_metadata_leaves_host_unknown(client: TestClient) -> None:
    """Scenario B: No host metadata -> host is Unknown, creator is Alex, all speakers are Guest."""
    res = client.post(
        "/api/meetings",
        json={
            "title": "Cross-Team Catchup",
            "started_at": "2026-12-13T10:00:00Z",
            "channel_slug": "product",
            "source": "upload",
            "participants": [],
            "transcript_format": "plaintext",
            "transcript": (
                "Sarah: Launch assets are open for team review today.\n"
                "Alex: I will share the updated schedule.\n"
                "Priya: Backend monitoring is green.\n"
                "Sarah: Onboarding copy looks clear so far.\n"
                "Alex: Sounds good."
            ),
        },
    )
    assert res.status_code == 201, res.text
    created = res.json()

    assert created["created_by"] == "Alex Morgan"
    assert created["host_name"] is None
    assert created["hosted_by_me"] is False
    assert [(p["name"], p["role"]) for p in created["participants"]] == [
        ("Sarah", "guest"),
        ("Alex", "guest"),
        ("Priya", "guest"),
    ]
    assert [s["speaker_label"] for s in created["segments"]] == ["Sarah", "Alex", "Priya", "Sarah", "Alex"]
    assert len(created["summary"]["overview"]) > 0
    assert len(created["action_items"]) == 1

    # Persists across GET detail and library list and search
    fetched = client.get(f"/api/meetings/{created['id']}").json()
    assert fetched["host_name"] is None
    assert fetched["created_by"] == "Alex Morgan"

    listing = client.get("/api/meetings").json()
    row = next(m for m in listing if m["id"] == created["id"])
    assert row["host_name"] is None
    assert row["created_by"] == "Alex Morgan"
    assert [p["name"] for p in row["participants"]] == ["Sarah", "Alex", "Priya"]

    # Missing host meeting must NOT show up under hosted=me
    hosted_me = client.get("/api/meetings", params={"hosted": "me"}).json()
    assert all(m["id"] != created["id"] for m in hosted_me)


def test_scenario_c_creator_is_also_actual_host_via_metadata(client: TestClient) -> None:
    """Scenario C: Host: Alex Morgan + speakers Alex Morgan, Sarah, Priya Shah -> Alex Morgan = Host."""
    res = client.post(
        "/api/meetings",
        json={
            "title": "Alex Hosted Sync",
            "channel_slug": "product",
            "source": "upload",
            "participants": [],
            "transcript_format": "plaintext",
            "transcript": (
                "Host: Alex Morgan\n"
                "Alex Morgan: Welcome everyone.\n"
                "Sarah: I will prepare the customer brief.\n"
                "Priya Shah: API telemetry looks healthy."
            ),
        },
    )
    assert res.status_code == 201, res.text
    detail = res.json()
    assert detail["created_by"] == "Alex Morgan"
    assert detail["host_name"] == "Alex Morgan"
    assert detail["hosted_by_me"] is True
    assert [(p["name"], p["role"]) for p in detail["participants"]] == [
        ("Alex Morgan", "host"),
        ("Sarah", "guest"),
        ("Priya Shah", "guest"),
    ]


def test_metadata_labels_never_treated_as_participants(client: TestClient) -> None:
    res = client.post(
        "/api/meetings",
        json={
            "title": "Metadata Exclusion Check",
            "channel_slug": "uploads",
            "source": "upload",
            "participants": ["Host", "Date", "Participants", "Guest", "Speaker", "Maya"],
            "transcript_format": "plaintext",
            "transcript": (
                "Date: 2026-12-13\n"
                "Host: Unknown\n"
                "Participants: Guest, Speaker, Maya\n"
                "Guest: I will share the deck.\n"
                "Speaker: Sounds good.\n"
                "Maya: I'll follow up tomorrow."
            ),
        },
    )
    assert res.status_code == 201, res.text
    detail = res.json()
    assert detail["host_name"] is None
    assert [(p["name"], p["role"]) for p in detail["participants"]] == [("Maya", "guest")]


def test_duplicate_casing_dedupes_while_keeping_first_and_full_names_separate(client: TestClient) -> None:
    res = client.post(
        "/api/meetings",
        json={
            "title": "Duplicate Speakers Test",
            "channel_slug": "engineering",
            "source": "upload",
            "participants": ["  alex   morgan  ", "priya shah"],
            "transcript_format": "plaintext",
            "transcript": (
                "Sarah: First line.\n"
                "sarah: Repeated speaker with lowercase.\n"
                "alex: Short name lowercase.\n"
                "Alex: Short name titlecase.\n"
                "Alex Morgan: Full name.\n"
                "priya: Short name lowercase.\n"
                "Priya Shah: Full name.\n"
                "Sarah: Closing line."
            ),
        },
    )
    assert res.status_code == 201, res.text
    names = [p["name"] for p in res.json()["participants"]]
    assert names == ["Sarah", "Alex", "Alex Morgan", "Priya", "Priya Shah"]


def test_upload_txt_vtt_and_json_follow_same_host_and_participant_rules(client: TestClient) -> None:
    # 1. TXT upload with Host: Priya and Participants: Priya, Rahul, Emma
    txt_bytes = (
        b"Host: Priya\n"
        b"Participants: Priya, Rahul, Emma\n"
        b"Priya: Kickoff complete.\n"
        b"Rahul: I will deploy to staging.\n"
        b"Emma: Docs are updated.\n"
    )
    txt_res = client.post(
        "/api/meetings/upload",
        data={"title": "TXT Host Upload"},
        files={"file": ("hiring.txt", txt_bytes, "text/plain")},
    )
    assert txt_res.status_code == 201, txt_res.text
    txt_detail = txt_res.json()
    assert txt_detail["created_by"] == "Alex Morgan"
    assert txt_detail["host_name"] == "Priya"
    assert [(p["name"], p["role"]) for p in txt_detail["participants"]] == [
        ("Priya", "host"),
        ("Rahul", "guest"),
        ("Emma", "guest"),
    ]

    # 2. VTT upload with NOTE Host metadata vs no first-name alias auto-merge
    vtt_bytes = b"""WEBVTT

NOTE Host: alex

00:00:00.000 --> 00:00:04.000
<v sarah>Welcome everyone.

00:00:04.000 --> 00:00:08.000
<v Alex>I will send the deck.

00:00:08.000 --> 00:00:12.000
<v priya>I'll check the logs.
"""
    vtt_res = client.post(
        "/api/meetings/upload",
        data={"title": "VTT Host Resolution"},
        files={"file": ("launch.vtt", vtt_bytes, "text/vtt")},
    )
    assert vtt_res.status_code == 201, vtt_res.text
    vtt_detail = vtt_res.json()
    assert vtt_detail["created_by"] == "Alex Morgan"
    assert vtt_detail["host_name"] == "Alex"
    assert [(p["name"], p["role"]) for p in vtt_detail["participants"]] == [
        ("Sarah", "guest"),
        ("Alex", "host"),
        ("Priya", "guest"),
    ]

    # 3. JSON upload without host metadata -> Unknown host, Alex not added
    json_bytes = json.dumps(
        [
            {"speaker": "Rahul", "start": 0, "end": 4, "text": "Checking telemetry."},
            {"speaker": "Emma", "start": 4, "end": 8, "text": "I will share dashboard links."},
        ]
    ).encode("utf-8")
    json_res = client.post(
        "/api/meetings/upload",
        data={"title": "JSON Unhosted Upload"},
        files={"file": ("sync.json", json_bytes, "application/json")},
    )
    assert json_res.status_code == 201, json_res.text
    json_detail = json_res.json()
    assert json_detail["created_by"] == "Alex Morgan"
    assert json_detail["host_name"] is None
    assert [(p["name"], p["role"]) for p in json_detail["participants"]] == [
        ("Rahul", "guest"),
        ("Emma", "guest"),
    ]


def test_editing_host_and_participants_preserves_creator_across_refresh(client: TestClient) -> None:
    created = client.post(
        "/api/meetings",
        json={
            "title": "Independent Host Edit",
            "channel_slug": "product",
            "source": "upload",
            "participants": [],
            "transcript_format": "plaintext",
            "transcript": "Sarah: First note.\nPriya: Second note.",
        },
    ).json()
    assert created["created_by"] == "Alex Morgan"
    assert created["host_name"] is None

    # Assign Priya as host via PATCH; creator must remain Alex Morgan
    patched_host = client.patch(
        f"/api/meetings/{created['id']}",
        json={"host_name": "priya"},
    )
    assert patched_host.status_code == 200
    assert patched_host.json()["created_by"] == "Alex Morgan"
    assert patched_host.json()["host_name"] == "Priya"
    assert patched_host.json()["hosted_by_me"] is False

    # Clear host back to Unknown and add participant; creator still Alex Morgan
    cleared = client.patch(
        f"/api/meetings/{created['id']}",
        json={
            "host_name": None,
            "participants": [
                {"id": patched_host.json()["participants"][0]["id"], "name": "sarah", "role": "guest"},
                {"id": patched_host.json()["participants"][1]["id"], "name": "Priya", "role": "guest"},
                {"name": "  rahul  ", "role": "guest"},
            ],
        },
    )
    assert cleared.status_code == 200
    refetched = client.get(f"/api/meetings/{created['id']}").json()
    assert refetched["created_by"] == "Alex Morgan"
    assert refetched["host_name"] is None
    assert [(p["name"], p["role"]) for p in refetched["participants"]] == [
        ("Sarah", "guest"),
        ("Priya", "guest"),
        ("Rahul", "guest"),
    ]


def test_existing_meeting_backfill_adds_missing_speaker_without_changing_host_or_labels(
    test_db_session_factory,
) -> None:
    TestingSessionLocal, _ = test_db_session_factory

    with TestingSessionLocal() as db:
        owner = db.scalar(select(User))
        channel = db.scalar(select(Channel).where(Channel.slug == "product"))
        assert owner is not None and channel is not None

        legacy = Meeting(
            owner_id=owner.id,
            channel_id=channel.id,
            title="Legacy Partial Participants Meeting",
            started_at=owner.created_at,
            duration_seconds=24,
            language="en",
            source="upload",
        )
        db.add(legacy)
        db.flush()

        db.add(Participant(meeting_id=legacy.id, name="Priya", role="host", avatar_color="#0EA5E9"))
        db.add(Participant(meeting_id=legacy.id, name="Rahul", role="guest", avatar_color="#10B981"))
        db.add(Summary(meeting_id=legacy.id, overview="Legacy", notes="", source="extractive", template="general"))

        for idx, (spk, txt) in enumerate(
            [
                ("Date", "2026-12-13"),
                ("Sarah", "Let's check launch assets."),
                ("Priya", "API is ready."),
                ("Sarah", "One more note."),
            ]
        ):
            db.add(
                TranscriptSegment(
                    meeting_id=legacy.id,
                    speaker_id=None,
                    speaker_label=spk,
                    start_ms=idx * 8000,
                    end_ms=(idx + 1) * 8000,
                    text=txt,
                    position=idx,
                )
            )
        db.commit()
        legacy_id = legacy.id

    with TestingSessionLocal() as db:
        added = sync_missing_transcript_participants(db)
        assert added == 1
        assert sync_missing_transcript_participants(db) == 0

        participants = db.scalars(
            select(Participant).where(Participant.meeting_id == legacy_id).order_by(Participant.id)
        ).all()
        assert [(p.name, p.role) for p in participants] == [
            ("Priya", "host"),
            ("Rahul", "guest"),
            ("Sarah", "guest"),
        ]


def test_qbr_standalone_title_not_parsed_as_speaker_in_upload_and_paste(client: TestClient) -> None:
    """TXT upload, paste, and VTT workflows exclude standalone meeting titles and metadata headers."""
    qbr_transcript = (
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

    upload_res = client.post(
        "/api/meetings/upload",
        data={
            "title": "Quarterly Business Review",
            "channel_slug": "product",
            "source": "upload",
        },
        files={"file": ("quarterly-business-review.txt", qbr_transcript.encode("utf-8"), "text/plain")},
    )
    assert upload_res.status_code == 201, upload_res.text
    uploaded = upload_res.json()

    expected_speakers = [
        "Priya", "Rahul", "Priya", "Emma", "Priya",
        "Rahul", "Emma", "Priya", "Rahul", "Emma", "Priya",
    ]
    assert uploaded["title"] == "Quarterly Business Review"
    assert uploaded["host_name"] == "Priya"
    assert [s["speaker_label"] for s in uploaded["segments"]] == expected_speakers
    assert len(uploaded["segments"]) == 11
    assert uploaded["segments"][0]["start_ms"] == 0
    assert [(p["name"], p["role"]) for p in uploaded["participants"]] == [
        ("Priya", "host"),
        ("Rahul", "guest"),
        ("Emma", "guest"),
    ]

    paste_res = client.post(
        "/api/meetings",
        json={
            "title": "Quarterly Business Review",
            "channel_slug": "product",
            "source": "upload",
            "participants": [],
            "transcript_format": "plaintext",
            "transcript": qbr_transcript,
        },
    )
    assert paste_res.status_code == 201, paste_res.text
    pasted = paste_res.json()
    assert pasted["title"] == "Quarterly Business Review"
    assert pasted["host_name"] == "Priya"
    assert [s["speaker_label"] for s in pasted["segments"]] == expected_speakers
    assert len(pasted["segments"]) == 11

    vtt_qbr = (
        "WEBVTT\n\n"
        "Quarterly Business Review\n"
        "Date: December 13, 2026\n"
        "Host: Priya\n"
        "Participants: Priya, Rahul, Emma\n\n"
        "00:00:00.000 --> 00:00:06.000\n"
        "Priya: Welcome everyone.\n\n"
        "00:00:06.000 --> 00:00:12.000\n"
        "Rahul: I will prepare the sales performance report by Monday.\n"
    )
    vtt_res = client.post(
        "/api/meetings/upload",
        data={"title": "Quarterly Business Review", "channel_slug": "product"},
        files={"file": ("qbr.vtt", vtt_qbr.encode("utf-8"), "text/vtt")},
    )
    assert vtt_res.status_code == 201, vtt_res.text
    vtt_detail = vtt_res.json()
    assert vtt_detail["title"] == "Quarterly Business Review"
    assert vtt_detail["host_name"] == "Priya"
    assert [s["speaker_label"] for s in vtt_detail["segments"]] == ["Priya", "Rahul"]
    assert [(p["name"], p["role"]) for p in vtt_detail["participants"]] == [
        ("Priya", "host"),
        ("Rahul", "guest"),
        ("Emma", "guest"),
    ]


def test_participant_normalization_casing_whitespace_dedup_and_metadata_exclusion(
    client: TestClient,
    test_db_session_factory,
) -> None:
    TestingSessionLocal, _ = test_db_session_factory

    res = client.post(
        "/api/meetings",
        json={
            "title": "Normalization Matrix",
            "channel_slug": "product",
            "source": "upload",
            "participants": [
                "  alex  ",
                "Alex",
                "  alex   morgan  ",
                "priya",
                "Priya Shah",
                "sarah   o'connor",
                "Alex McDonald",
                "Date",
                "Host",
                "Participants",
                "Speaker",
                "Organizer",
            ],
            "transcript_format": "plaintext",
            "transcript": (
                "Date: 2026-12-13\n"
                "Host: priya\n"
                "Participants: PRIYA, sarah, alex, Organizer\n"
                "alex: First update.\n"
                "SARAH: Second update.\n"
                "priya: Third update.\n"
            ),
        },
    )
    assert res.status_code == 201, res.text
    detail = res.json()
    assert detail["host_name"] == "Priya"
    assert [(p["name"], p["role"]) for p in detail["participants"]] == [
        ("Alex", "guest"),
        ("Sarah", "guest"),
        ("Priya", "host"),
        ("Alex Morgan", "guest"),
        ("Priya Shah", "guest"),
        ("Sarah O'Connor", "guest"),
        ("Alex McDonald", "guest"),
    ]

    # Filtering by collapsed/case-insensitive participant query works consistently
    filtered = client.get("/api/meetings", params={"participant": "  sarah   o'connor "}).json()
    assert [m["id"] for m in filtered] == [detail["id"]]

    # PATCH deduplicates case-insensitively and rejects metadata labels
    bad_patch = client.patch(
        f"/api/meetings/{detail['id']}",
        json={"participants": [{"name": "Organizer", "role": "guest"}]},
    )
    assert bad_patch.status_code == 400

    dedup_patch = client.patch(
        f"/api/meetings/{detail['id']}",
        json={
            "participants": [
                {"id": detail["participants"][0]["id"], "name": "alex", "role": "guest"},
                {"name": "  ALEX  ", "role": "guest"},
                {"id": detail["participants"][1]["id"], "name": "sarah", "role": "guest"},
                {"id": detail["participants"][2]["id"], "name": "priya", "role": "host"},
            ]
        },
    )
    assert dedup_patch.status_code == 200
    assert [p["name"] for p in dedup_patch.json()["participants"]] == ["Alex", "Sarah", "Priya"]

    # Legacy DB startup normalization cleans casing, deduplicates same-meeting variants, and removes metadata rows
    with TestingSessionLocal() as db:
        owner = db.scalar(select(User))
        channel = db.scalar(select(Channel).where(Channel.slug == "product"))
        assert owner is not None and channel is not None

        legacy = Meeting(
            owner_id=owner.id,
            channel_id=channel.id,
            title="Legacy Dirty Participants",
            started_at=owner.created_at,
            duration_seconds=16,
            language="en",
            source="upload",
        )
        db.add(legacy)
        db.flush()

        p_lower = Participant(meeting_id=legacy.id, name="sarah", role="guest", avatar_color="#0EA5E9")
        p_upper = Participant(meeting_id=legacy.id, name="SARAH", role="host", avatar_color="#0EA5E9")
        p_alex = Participant(meeting_id=legacy.id, name="  alex ", role="guest", avatar_color="#10B981")
        p_meta = Participant(meeting_id=legacy.id, name="Date", role="guest", avatar_color="#6E49F2")
        p_host_meta = Participant(meeting_id=legacy.id, name="Host", role="guest", avatar_color="#6E49F2")
        db.add_all([p_lower, p_upper, p_alex, p_meta, p_host_meta])
        db.flush()

        db.add_all(
            [
                TranscriptSegment(
                    meeting_id=legacy.id,
                    speaker_id=p_lower.id,
                    speaker_label="sarah",
                    start_ms=0,
                    end_ms=8000,
                    text="Opening line.",
                    position=0,
                ),
                TranscriptSegment(
                    meeting_id=legacy.id,
                    speaker_id=p_alex.id,
                    speaker_label="alex",
                    start_ms=8000,
                    end_ms=16000,
                    text="Second line.",
                    position=1,
                ),
            ]
        )
        db.commit()
        legacy_id = legacy.id

    with TestingSessionLocal() as db:
        sync_missing_transcript_participants(db)
        rows = db.scalars(
            select(Participant).where(Participant.meeting_id == legacy_id).order_by(Participant.id)
        ).all()
        assert [(r.name, r.role) for r in rows] == [("Sarah", "host"), ("Alex", "guest")]
        segs = db.scalars(
            select(TranscriptSegment).where(TranscriptSegment.meeting_id == legacy_id).order_by(TranscriptSegment.position)
        ).all()
        assert [(s.speaker_label, s.speaker_id) for s in segs] == [
            ("Sarah", rows[0].id),
            ("Alex", rows[1].id),
        ]
