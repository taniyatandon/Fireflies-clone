from datetime import datetime, timezone
import sqlite3

from fastapi.testclient import TestClient

from app.database import build_engine, init_db
from app.models.meeting import Participant, TranscriptSegment
from app.services.notes_builder import build_extractive_notes


def _create_meeting(client: TestClient, title: str, participants: list[str], transcript: str) -> dict:
    res = client.post(
        "/api/meetings",
        json={
            "title": title,
            "started_at": "2026-12-12T10:00:00Z",
            "channel_slug": "product",
            "source": "upload",
            "participants": participants,
            "transcript_format": "plaintext",
            "transcript": transcript,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_controlled_case_1_confirmed_action_items_and_evidence(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC1 Confirmed commitments",
        ["Alex Morgan", "Priya Shah", "Jordan Lee"],
        (
            "Alex Morgan: Let's confirm ownership for the release checklist.\n"
            "Priya Shah: Yes, I will run the database backup verification before 5 PM today.\n"
            "Jordan Lee: Confirmed, I'll publish the updated pricing page right after QA.\n"
            "Alex Morgan: And I am going to send the release announcement to customers once Jordan finishes."
        ),
    )
    items = detail["action_items"]
    assert len(items) == 3
    assert all("confirm ownership" not in i["text"].lower() for i in items)
    assert [i["display_assignee"] for i in items] == ["Priya Shah", "Jordan Lee", "Alex Morgan"]
    assert items[0]["due_date_text"] == "before 5 PM today"
    assert items[0]["due_date_status"] == "confirmed"
    assert items[0]["source_segment_id"] == detail["segments"][1]["id"]
    assert items[0]["source_start_ms"] == detail["segments"][1]["start_ms"]


def test_controlled_case_2_suggested_but_rejected_tasks_excluded(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC2 Rejected suggestions",
        ["Maya Lin", "Alex Morgan", "Priya Shah", "Jordan Lee"],
        (
            "Maya Lin: We should probably rewrite the entire authentication service in Rust.\n"
            "Alex Morgan: No, let's reject that idea for this quarter—it is completely out of scope.\n"
            "Priya Shah: Maybe we need to build a custom Slack bot too?\n"
            "Jordan Lee: Let's hold off on any Slack bot work and revisit it next year."
        ),
    )
    assert detail["action_items"] == []
    assert "later revised" in detail["summary"]["overview"].lower()
    assert "out of scope" in detail["summary"]["overview"].lower()


def test_controlled_case_3_disagreements_keep_resolution_not_rejected_proposal(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC3 Disagreement resolution",
        ["Alex Morgan", "Priya Shah", "Jordan Lee"],
        (
            "Alex Morgan: We should launch the public beta on Friday.\n"
            "Priya Shah: I strongly disagree—our p95 latency spikes under load, so Friday is unsafe.\n"
            "Jordan Lee: I agree with Priya. Let's delay the launch until Wednesday next week.\n"
            "Alex Morgan: Fair point. We will not launch Friday; let's push the beta to next Wednesday.\n"
            "Priya Shah: Sounds good, I will benchmark the connection pool by Monday afternoon."
        ),
    )
    overview = detail["summary"]["overview"]
    assert "strongly disagree" in overview.lower()
    assert "next wednesday" in overview.lower()
    assert "later revised" in overview.lower()

    texts = [i["text"].lower() for i in detail["action_items"]]
    assert not any("public beta on friday" in t for t in texts)
    assert any("benchmark the connection pool" in t for t in texts)
    assert len(detail["action_items"]) == 2
    priya_task = next(i for i in detail["action_items"] if "benchmark" in i["text"].lower())
    assert priya_task["display_assignee"] == "Priya Shah"
    assert priya_task["due_date"] is None
    assert priya_task["due_date_text"] == "by Monday afternoon"
    assert priya_task["due_date_status"] == "unresolved"


def test_controlled_case_4_unassigned_and_third_person_delegated_tasks(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC4 Unassigned & delegated",
        ["Alex Morgan", "Priya Shah", "Jordan Lee"],
        (
            "Alex Morgan: Someone needs to update the onboarding screenshots before the partner demo.\n"
            "Priya Shah: Also, Jordan should audit the broken footer links on the marketing site.\n"
            "Jordan Lee: Noted, though nobody volunteered yet to rotate the staging API keys.\n"
            "Alex Morgan: Action item: rotate the staging API keys and update the onboarding screenshots."
        ),
    )
    items = detail["action_items"]
    assert len(items) == 3

    screenshots = next(i for i in items if "onboarding screenshots" in i["text"].lower())
    assert screenshots["display_assignee"] is None
    assert screenshots["due_date_text"] == "before the partner demo"

    footer = next(i for i in items if "footer links" in i["text"].lower())
    assert footer["display_assignee"] == "Jordan Lee"

    keys = next(i for i in items if "staging api keys" in i["text"].lower())
    assert keys["display_assignee"] is None


def test_controlled_case_5_explicit_deadlines(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC5 Explicit deadlines",
        ["Priya Shah", "Alex Morgan", "Jordan Lee"],
        (
            "Priya Shah: I will send the SOC2 compliance checklist by Thursday at 3 PM.\n"
            "Alex Morgan: Jordan, can you deliver the final Figma prototype by December 18?\n"
            "Jordan Lee: Yes, I'll share the final Figma prototype by December 18.\n"
            "Alex Morgan: Great, I will sign the vendor contract on December 20."
        ),
    )
    items = detail["action_items"]
    assert len(items) == 3
    assert items[0]["display_assignee"] == "Priya Shah"
    assert items[0]["due_date"] is None
    assert items[0]["due_date_text"] == "by Thursday at 3 PM"
    assert items[0]["due_date_status"] == "unresolved"

    assert items[1]["display_assignee"] == "Jordan Lee"
    assert items[1]["due_date"] == "2026-12-18"
    assert items[1]["due_date_text"] == "by December 18"
    assert items[1]["due_date_status"] == "confirmed"

    assert items[2]["display_assignee"] == "Alex Morgan"
    assert items[2]["due_date"] == "2026-12-20"
    assert items[2]["due_date_text"] == "on December 20"
    assert items[2]["due_date_status"] == "confirmed"


def test_controlled_case_6_uncertain_deadlines_never_invent_dates(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC6 Uncertain deadlines",
        ["Maya Lin", "Priya Shah", "Alex Morgan"],
        (
            "Maya Lin: We might target early January, maybe January 10 if QA finishes on time, otherwise late Q1.\n"
            "Priya Shah: Server provisioning could take anywhere from three days to three weeks depending on procurement.\n"
            "Alex Morgan: Let's not commit to a firm date yet; we will revisit the launch window once QA settles."
        ),
    )
    assert detail["action_items"] == []
    assert "maybe january 10" in detail["summary"]["overview"].lower()

    # Even when a concrete commitment has a tentative timeframe, due_date stays null and status is tentative.
    tentative = _create_meeting(
        client,
        "Tentative commitment deadline",
        ["Maya Lin"],
        "Maya Lin: I will deploy the analytics worker around January 10 if QA finishes on time.",
    )
    assert len(tentative["action_items"]) == 1
    assert tentative["action_items"][0]["due_date"] is None
    assert tentative["action_items"][0]["due_date_status"] == "tentative"
    assert "January 10" in (tentative["action_items"][0]["due_date_text"] or "")


def test_controlled_case_7_unanswered_questions_not_converted_to_tasks(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC7 Unanswered questions",
        ["Priya Shah", "Jordan Lee", "Alex Morgan"],
        (
            "Priya Shah: Do Enterprise customers require SAML 2.0 on day one or can it wait until v1.1?\n"
            "Jordan Lee: Also, what is our fallback rate limit if the primary Redis cluster fails over?\n"
            "Alex Morgan: Good questions—nobody on this call knows either answer yet, so let's table both for now.\n"
            "Priya Shah: Okay, moving on to spacing tweaks in the sidebar."
        ),
    )
    assert detail["action_items"] == []
    assert "nobody on this call knows either answer yet" in detail["summary"]["overview"].lower()
    assert "Saml" in detail["topics"]


def test_controlled_case_8_contradictory_statements_include_late_retraction(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC8 Contradictions",
        ["Alex Morgan", "Priya Shah", "Jordan Lee"],
        (
            "Alex Morgan: Zero customer accounts were impacted by this morning's billing outage.\n"
            "Jordan Lee: And overall API uptime stayed above 99.95 percent across every region.\n"
            "Priya Shah: Hold on, I just checked the live ledger—fourteen customer accounts were double-billed.\n"
            "Jordan Lee: Checking Datadog now—uptime actually dropped to 98.2 percent for forty minutes.\n"
            "Alex Morgan: Scratch my earlier statement: fourteen accounts were impacted and uptime fell to 98.2 percent."
        ),
    )
    assert detail["action_items"] == []
    overview = detail["summary"]["overview"]
    assert "later revised" in overview.lower()
    assert "scratch my earlier statement" in overview.lower()
    assert "Priya Shah:" in overview
    assert "Jordan Lee:" in overview


def test_controlled_case_9_multi_speaker_topic_delegation_and_no_mid_turn_truncation(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC9 Multi-speaker topic",
        ["Alex Morgan", "Priya Shah", "Jordan Lee", "Maya Lin"],
        (
            "Alex Morgan: Let's review the PostgreSQL migration strategy and zero-downtime indexing plan.\n"
            "Priya Shah: The database migration touches twelve million rows, so we must build indexes concurrently.\n"
            "Jordan Lee: During the database migration, what happens if schema locks queue behind long analytics queries?\n"
            "Maya Lin: Setting a two-second lock timeout ensures the migration aborts safely instead of blocking checkout.\n"
            "Priya Shah: Good call. I'll add the lock timeout and test the PostgreSQL migration on staging.\n"
            "Alex Morgan: And Jordan, please monitor database latency dashboards during the migration window."
        ),
    )
    assert detail["summary"]["overview"].startswith("Alex Morgan:")
    assert "later revised" not in detail["summary"]["overview"].lower()
    kp_texts = [kp["text"] for kp in detail["key_points"]]
    assert not any(t.endswith("Good call.") for t in kp_texts)
    assert any("add the lock timeout" in t.lower() for t in kp_texts)

    items = detail["action_items"]
    assert len(items) == 2
    assert items[0]["display_assignee"] == "Priya Shah"
    assert items[1]["display_assignee"] == "Jordan Lee"
    assert items[1]["due_date_text"] == "during the migration window"


def test_controlled_case_10_no_actionable_tasks_and_audit_false_positives(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "TC10 Non-actionable update",
        ["Alex Morgan", "Priya Shah", "Jordan Lee", "Maya Lin"],
        (
            "Alex Morgan: Welcome everyone to our quarterly company recap.\n"
            "Priya Shah: Last quarter our API served twelve million requests with 99.99 percent uptime.\n"
            "Jordan Lee: Customer satisfaction rose from forty-one to fifty-four after the redesign.\n"
            "Maya Lin: Revenue grew eighteen percent year over year while net churn stayed under two percent.\n"
            "Alex Morgan: We should all feel very proud of what the team accomplished, so let's enjoy a restful weekend!"
        ),
    )
    assert detail["action_items"] == []
    topics_lower = [t.lower() for t in detail["topics"]]
    assert "welcome" not in topics_lower
    assert "percent" not in topics_lower
    assert "api" in topics_lower or "uptime" in topics_lower

    # Specific false positives uncovered during seed audit must also be suppressed.
    fp_check = _create_meeting(
        client,
        "Audit FP regressions",
        ["Alex Morgan", "Priya Shah", "Devon Brooks"],
        (
            "Alex Morgan: What about removing a participant who only appears as an action item assignee?\n"
            "Devon Brooks: Already in the action item test case.\n"
            "Priya Shah: Nice touch. Taylor, feel free to drop whenever you need to."
        ),
    )
    assert fp_check["action_items"] == []


def test_ambiguous_first_name_not_guessed_as_owner() -> None:
    participants = [
        Participant(id=1, meeting_id=1, name="Alex Morgan", role="host"),
        Participant(id=2, meeting_id=1, name="Alex Rivera", role="guest"),
    ]
    segments = [
        TranscriptSegment(
            id=10,
            meeting_id=1,
            speaker_id=1,
            speaker_label="Alex Morgan",
            start_ms=0,
            end_ms=5000,
            text="Alex should publish the security notes tomorrow.",
            position=0,
        )
    ]
    notes = build_extractive_notes(segments, participants=participants)
    assert len(notes.action_items) == 1
    assert notes.action_items[0].assignee_id is None
    assert notes.action_items[0].assignee_label is None
    assert notes.action_items[0].commitment_status == "ambiguous"


def test_curated_seed_insights_match_transcripts(client: TestClient) -> None:
    meetings = client.get("/api/meetings").json()
    by_title = {m["title"]: client.get(f"/api/meetings/{m['id']}").json() for m in meetings}

    roadmap = by_title["Q1 roadmap review"]
    assert "sales requested" not in roadmap["summary"]["notes"].lower()
    assert all("legal" not in (ai["display_assignee"] or "").lower() for ai in roadmap["action_items"])
    assert all("ingestion and filters" not in ai["text"].lower() for ai in roadmap["action_items"])

    northstar = by_title["Northstar discovery call"]
    assert all("redlines" not in ai["text"].lower() for ai in northstar["action_items"])
    assert any(ai["due_date_text"] == "by Wednesday afternoon" for ai in northstar["action_items"])

    standup = by_title["Reliability standup"]
    assert all("database_url" not in kp["text"].lower() for kp in standup["key_points"])
    assert all("audit startup logging" not in ai["text"].lower() for ai in standup["action_items"])

    advisory = by_title["Advisory board excerpt"]
    assert len(advisory["action_items"]) == 1
    assert "readme" not in advisory["action_items"][0]["text"].lower()
    assert "briefing deck" not in advisory["action_items"][0]["text"].lower()


def test_safe_additive_sqlite_migration_preserves_existing_records(tmp_path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        PRAGMA foreign_keys=ON;
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            name VARCHAR(120) NOT NULL,
            email VARCHAR(255) NOT NULL UNIQUE,
            job_title VARCHAR(120) NOT NULL,
            avatar_color VARCHAR(16) NOT NULL,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE channels (
            id INTEGER PRIMARY KEY,
            name VARCHAR(80) NOT NULL,
            slug VARCHAR(80) NOT NULL UNIQUE,
            visibility VARCHAR(20) NOT NULL
        );
        CREATE TABLE meetings (
            id INTEGER PRIMARY KEY,
            owner_id INTEGER NOT NULL REFERENCES users(id),
            channel_id INTEGER NOT NULL REFERENCES channels(id),
            title VARCHAR(255) NOT NULL,
            started_at DATETIME NOT NULL,
            duration_seconds INTEGER NOT NULL,
            language VARCHAR(16) NOT NULL,
            source VARCHAR(32) NOT NULL,
            audio_url VARCHAR(512),
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE transcript_segments (
            id INTEGER PRIMARY KEY,
            meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
            speaker_id INTEGER,
            speaker_label VARCHAR(120) NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL,
            text TEXT NOT NULL,
            position INTEGER NOT NULL
        );
        CREATE TABLE action_items (
            id INTEGER PRIMARY KEY,
            meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
            assignee_id INTEGER,
            assignee_label VARCHAR(120),
            text TEXT NOT NULL,
            completed BOOLEAN NOT NULL,
            completed_at DATETIME,
            position INTEGER NOT NULL,
            created_at DATETIME NOT NULL
        );
        INSERT INTO users VALUES (1, 'Alex Morgan', 'alex@example.com', 'Product Lead', '#6E49F2', '2026-12-12 00:00:00');
        INSERT INTO channels VALUES (1, 'Product', 'product', 'public');
        INSERT INTO meetings VALUES (7, 1, 1, 'Existing User Meeting', '2026-12-12 10:00:00', 16, 'en', 'upload', NULL, '2026-12-12 10:00:00', '2026-12-12 10:00:00');
        INSERT INTO action_items VALUES (42, 7, NULL, 'Facilities', 'Preserve existing task', 0, NULL, 0, '2026-12-12 10:00:00');
        """
    )
    conn.commit()
    conn.close()

    engine, resolved = build_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        init_db(target_engine=engine, db_path=resolved)
    finally:
        engine.dispose()

    verify = sqlite3.connect(db_path)
    cols = {row[1] for row in verify.execute("PRAGMA table_info(action_items)").fetchall()}
    assert {"due_date", "due_date_text", "due_date_status", "commitment_status", "source_segment_id", "source_start_ms"}.issubset(cols)
    preserved_meeting = verify.execute("SELECT id, title FROM meetings WHERE id = 7").fetchone()
    preserved_ai = verify.execute("SELECT id, text, commitment_status FROM action_items WHERE id = 42").fetchone()
    verify.close()

    assert preserved_meeting == (7, "Existing User Meeting")
    assert preserved_ai == (42, "Preserve existing task", "confirmed")


def test_action_item_commitments_and_ownership_variants(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "Ownership & Commitment Variants",
        ["Alex Morgan", "Sarah Jenkins", "Priya Shah"],
        (
            "Priya Shah: I will prepare the report.\n"
            "Priya Shah: Alex will handle the checklist.\n"
            "Alex Morgan: Sarah, please send the final document.\n"
            "Priya Shah: Alex owns the release checklist."
        ),
    )
    items = detail["action_items"]
    assert len(items) == 4
    assert items[0]["text"] == "I will prepare the report."
    assert items[0]["display_assignee"] == "Priya Shah"
    assert items[0]["source_segment_id"] == detail["segments"][0]["id"]
    assert items[0]["source_start_ms"] == detail["segments"][0]["start_ms"]

    assert items[1]["text"] == "Alex will handle the checklist."
    assert items[1]["display_assignee"] == "Alex Morgan"
    assert items[1]["source_segment_id"] == detail["segments"][1]["id"]

    assert items[2]["text"] == "Sarah, please send the final document."
    assert items[2]["display_assignee"] == "Sarah Jenkins"
    assert items[2]["source_segment_id"] == detail["segments"][2]["id"]

    assert items[3]["text"] == "Alex owns the release checklist."
    assert items[3]["display_assignee"] == "Alex Morgan"
    assert items[3]["source_segment_id"] == detail["segments"][3]["id"]


def test_action_item_negative_cases_rejected(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "Non-commitments rejected",
        ["Alex Morgan", "Priya Shah", "Jordan Lee"],
        (
            "Alex Morgan: We need to finalize the launch plan.\n"
            "Alex Morgan: Let's review progress in our next meeting.\n"
            "Priya Shah: We should consider adding referrals.\n"
            "Jordan Lee: I might help with the landing page, but I am not committing yet.\n"
            "Alex Morgan: No, let's not add referrals."
        ),
    )
    assert detail["action_items"] == []


def test_action_item_explicit_and_unresolved_deadlines(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "Deadline Classification",
        ["Alex Morgan", "Sarah Jenkins", "Priya Shah", "Jordan Lee"],
        (
            "Priya Shah: I will deliver the audit pack by December 20, 2026.\n"
            "Sarah Jenkins: I'll circulate the agenda tomorrow.\n"
            "Jordan Lee: I will update the metrics by Friday.\n"
            "Alex Morgan: I will publish the FAQ before the launch."
        ),
    )
    items = detail["action_items"]
    assert len(items) == 4

    assert items[0]["due_date"] == "2026-12-20"
    assert items[0]["due_date_text"] == "by December 20, 2026"
    assert items[0]["due_date_status"] == "confirmed"

    # Meeting started_at is 2026-12-12, so tomorrow -> 2026-12-13
    assert items[1]["due_date"] == "2026-12-13"
    assert items[1]["due_date_text"] == "tomorrow"
    assert items[1]["due_date_status"] == "confirmed"

    assert items[2]["due_date"] is None
    assert items[2]["due_date_text"] == "by Friday"
    assert items[2]["due_date_status"] == "unresolved"

    assert items[3]["due_date"] is None
    assert items[3]["due_date_text"] == "before the launch"
    assert items[3]["due_date_status"] == "unresolved"


def test_action_item_multi_commitment_and_consecutive_sentences(client: TestClient) -> None:
    detail = _create_meeting(
        client,
        "Compound & Multi-Sentence Commitments",
        ["Alex Morgan", "Sarah Jenkins", "Priya Shah", "Jordan Lee"],
        (
            "Alex Morgan: Priya will run the migration test by Friday, and I'll send the customer notice tomorrow.\n"
            "Priya Shah: I will prepare the Q4 launch checklist. It needs to go out by December 20, 2026.\n"
            "Jordan Lee: The billing banner has a broken link.\n"
            "Sarah Jenkins: I'll fix that tomorrow."
        ),
    )
    items = detail["action_items"]
    assert len(items) == 4

    # Multiple commitments in one sentence get separate owners & deadlines
    assert "migration test" in items[0]["text"].lower()
    assert items[0]["display_assignee"] == "Priya Shah"
    assert items[0]["due_date"] is None
    assert items[0]["due_date_text"] == "by Friday"
    assert items[0]["due_date_status"] == "unresolved"
    assert items[0]["source_segment_id"] == detail["segments"][0]["id"]

    assert "customer notice" in items[1]["text"].lower()
    assert items[1]["display_assignee"] == "Alex Morgan"
    assert items[1]["due_date"] == "2026-12-13"
    assert items[1]["due_date_text"] == "tomorrow"
    assert items[1]["due_date_status"] == "confirmed"
    assert items[1]["source_segment_id"] == detail["segments"][0]["id"]

    # Trailing deadline sentence merged onto commitment
    assert "q4 launch checklist" in items[2]["text"].lower()
    assert items[2]["display_assignee"] == "Priya Shah"
    assert items[2]["due_date"] == "2026-12-20"
    assert items[2]["due_date_text"] == "by December 20, 2026"
    assert items[2]["source_segment_id"] == detail["segments"][1]["id"]

    # Anaphoric pronoun ("that") resolved with preceding segment context, attributed to Sarah
    assert "billing banner" in items[3]["text"].lower()
    assert items[3]["display_assignee"] == "Sarah Jenkins"
    assert items[3]["due_date"] == "2026-12-13"
    assert items[3]["source_segment_id"] == detail["segments"][3]["id"]
    assert items[3]["source_start_ms"] == detail["segments"][3]["start_ms"]


def test_unassigned_task_never_defaults_to_host_or_logged_in_user(client: TestClient) -> None:
    # Host / default user is Alex Morgan, speaker is Priya Shah, task has no owner
    detail = _create_meeting(
        client,
        "Unassigned stays unassigned",
        ["Alex Morgan", "Priya Shah"],
        "Priya Shah: Action item: rotate the staging API keys.",
    )
    assert len(detail["action_items"]) == 1
    assert detail["action_items"][0]["assignee_id"] is None
    assert detail["action_items"][0]["assignee_label"] is None
    assert detail["action_items"][0]["display_assignee"] is None

