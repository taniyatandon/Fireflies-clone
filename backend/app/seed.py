from datetime import datetime, timedelta, timezone
import logging
import math

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.meeting import (
    ActionItem,
    Channel,
    Chapter,
    Meeting,
    Participant,
    Summary,
    SummaryPoint,
    Topic,
    TranscriptSegment,
    User,
)
from app.utils.colors import avatar_color_for_name, normalize_topic

logger = logging.getLogger(__name__)

DEFAULT_USER_NAME = "Alex Morgan"
DEFAULT_USER_EMAIL = "alex@example.com"
DEFAULT_USER_TITLE = "Product Lead"
DEFAULT_USER_COLOR = "#6E49F2"

DEFAULT_CHANNELS = [
    {"name": "Product", "slug": "product", "visibility": "public"},
    {"name": "Sales", "slug": "sales", "visibility": "public"},
    {"name": "Engineering", "slug": "engineering", "visibility": "public"},
    {"name": "Interviews", "slug": "interviews", "visibility": "private"},
    {"name": "Uploads", "slug": "uploads", "visibility": "private"},
]


def ensure_default_user_and_channels(db: Session) -> tuple[User, dict[str, Channel]]:
    """Ensure the default workspace user and standard channels exist."""
    user = db.scalar(select(User).where(User.email == DEFAULT_USER_EMAIL))
    if user is None:
        user = User(
            name=DEFAULT_USER_NAME,
            email=DEFAULT_USER_EMAIL,
            job_title=DEFAULT_USER_TITLE,
            avatar_color=DEFAULT_USER_COLOR,
        )
        db.add(user)
        db.flush()

    channels_by_slug: dict[str, Channel] = {}
    existing_channels = db.scalars(select(Channel)).all()
    for ch in existing_channels:
        channels_by_slug[ch.slug] = ch

    for spec in DEFAULT_CHANNELS:
        if spec["slug"] not in channels_by_slug:
            channel = Channel(**spec)
            db.add(channel)
            db.flush()
            channels_by_slug[channel.slug] = channel

    return user, channels_by_slug


def _build_segments(
    lines: list[tuple[str, int, int, str]],
) -> list[dict]:
    """Convert compact (speaker, start_ms, end_ms, text) tuples into segment specs."""
    return [
        {
            "speaker": speaker,
            "start_ms": start_ms,
            "end_ms": end_ms,
            "text": text,
            "position": idx,
        }
        for idx, (speaker, start_ms, end_ms, text) in enumerate(lines)
    ]


def _curated_meetings_spec(now: datetime) -> list[dict]:
    today_base = now.replace(hour=9, minute=30, second=0, microsecond=0)
    yesterday_base = (now - timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    three_days_ago = (now - timedelta(days=3)).replace(hour=14, minute=0, second=0, microsecond=0)
    five_days_ago = (now - timedelta(days=5)).replace(hour=16, minute=15, second=0, microsecond=0)

    # 1. Q1 roadmap review — Today, ~45 min, Alex host, Product, notetaker
    # Includes an intentional timestamp gap between segments 14 & 15 (960_000 -> 1_020_000)
    # and a final cue ending at 2_700_000 ms (45:00 -> 2700s).
    roadmap_lines = [
        ("Alex Morgan", 0, 52_000, "Thanks everyone for joining the Q1 roadmap review. Let's align on the March beta scope and milestones."),
        ("Priya Shah", 52_000, 118_000, "Happy to walk through the backend readiness first. Our transcript ingestion pipeline is passing all schema checks."),
        ("Jordan Lee", 118_000, 185_000, "On the design side, the two-pane notepad layout is locked and ready for frontend integration."),
        ("Maya Lin", 185_000, 248_000, "Customer feedback from last week strongly favored faster transcript search and speaker filtering."),
        ("Alex Morgan", 248_000, 315_000, "That lines up with our beta criteria. If search and playback sync feel effortless, everything else is secondary."),
        ("Priya Shah", 315_000, 390_000, "Let's double check timestamp precision. Storing integer milliseconds avoids rounding drift across WebVTT and JSON."),
        ("Jordan Lee", 390_000, 465_000, "Agreed. Also, users expect clicking any line to seek immediately without fighting the auto-scroll."),
        ("Maya Lin", 465_000, 540_000, "What happens when someone scrolls up to re-read an earlier decision while playback continues?"),
        ("Alex Morgan", 540_000, 615_000, "Manual scrolling should pause auto-follow and reveal a Sync button so they stay in control."),
        ("Jordan Lee", 615_000, 690_000, "Yes, and clicking Sync jumps smoothly back to the active line without restarting playback."),
        ("Priya Shah", 690_000, 765_000, "We also need to verify chapter markers on the seek bar so reviewers can jump across agenda blocks."),
        ("Maya Lin", 765_000, 835_000, "Sales asked whether curated meetings and uploaded transcripts look distinct in the summary pane."),
        ("Alex Morgan", 835_000, 905_000, "Uploaded transcripts will clearly show an Extractive summary badge and offer a Regenerate button."),
        ("Priya Shah", 905_000, 960_000, "Let's take a quick one-minute pause while I pull up the March rollout timeline slides."),
        # 60-second intentional gap: [960_000, 1_020_000) has no active segment
        ("Priya Shah", 1_020_000, 1_110_000, "Okay, screen share is back. Here is the week-by-week rollout schedule leading up to the March 18 beta."),
        ("Alex Morgan", 1_110_000, 1_205_000, "Week one focuses on library filters: date presets, duration buckets, host filter, and channel views."),
        ("Jordan Lee", 1_205_000, 1_295_000, "I'll finalize the row action menu with details drawer, copy link, rename, export, and delete."),
        ("Maya Lin", 1_295_000, 1_385_000, "Can we ensure the copy link button works even inside the team sharing placeholder dialog?"),
        ("Alex Morgan", 1_385_000, 1_475_000, "Definitely. Every visible button should perform real work or clearly state that a capability is coming soon."),
        ("Priya Shah", 1_475_000, 1_565_000, "For action items, we're supporting both linked meeting participants and free-text assignee labels."),
        ("Maya Lin", 1_565_000, 1_655_000, "That's huge for cross-functional follow-ups like Legal or Facilities where the owner wasn't on the call."),
        ("Jordan Lee", 1_655_000, 1_750_000, "I'll add an assignee dropdown with an option to enter a custom label right inside the action item row."),
        ("Alex Morgan", 1_750_000, 1_845_000, "Let's review export requirements. Customers want clean Markdown and plain text downloads."),
        ("Priya Shah", 1_845_000, 1_940_000, "The export endpoint will stream Markdown or TXT with overview, key points, action items, and full transcript."),
        ("Maya Lin", 1_940_000, 2_035_000, "How are we handling mobile or narrower laptop viewports?"),
        ("Jordan Lee", 2_035_000, 2_130_000, "Below the large breakpoint, the sidebar collapses into a sheet and the summary stacks cleanly above the transcript."),
        ("Alex Morgan", 2_130_000, 2_230_000, "What about latency for transcript search and global command search?"),
        ("Priya Shah", 2_230_000, 2_330_000, "At our workspace scale, indexed SQLite queries return snippets in under ten milliseconds."),
        ("Maya Lin", 2_330_000, 2_430_000, "Before beta, we should run a full usability walkthrough across five seeded and uploaded transcripts."),
        ("Jordan Lee", 2_430_000, 2_525_000, "I will schedule the design QA session for Thursday afternoon and share the checklist."),
        ("Priya Shah", 2_525_000, 2_615_000, "And I will publish the API contract tests so frontend and backend stay locked together."),
        ("Alex Morgan", 2_615_000, 2_700_000, "Great session everyone. Let's lock these action items and reconvene on Monday morning."),
    ]

    # 2. Northstar discovery call — Today, ~30 min, Alex host, Sales, notetaker
    northstar_lines = [
        ("Alex Morgan", 0, 58_000, "Thanks for making time today, Elena and Marcus. We'd love to learn how Northstar runs post-meeting follow-ups."),
        ("Elena Vance", 58_000, 124_000, "Thanks Alex. Right now our account executives juggle rough docs and Slack threads after every discovery call."),
        ("Marcus Reed", 124_000, 190_000, "The biggest friction is finding exact customer quotes two weeks later when preparing a renewal proposal."),
        ("Samira Patel", 190_000, 255_000, "We also lose track of who committed to security questionnaires versus pricing approvals."),
        ("Alex Morgan", 255_000, 320_000, "When you review a recorded call today, do you read the full transcript or jump straight to key moments?"),
        ("Elena Vance", 320_000, 392_000, "Always key moments first. An executive summary plus clickable chapters saves at least twenty minutes per call."),
        ("Marcus Reed", 392_000, 465_000, "And when I search for a keyword like SOC2 or procurement, I want to click the match and hear that exact spot."),
        ("Alex Morgan", 465_000, 535_000, "That's the core workflow we built around: synced summary chapters, transcript search, and playback seeking."),
        ("Samira Patel", 535_000, 610_000, "Can we assign action items to someone outside the call, like our Security Review desk?"),
        ("Alex Morgan", 610_000, 680_000, "Yes, action items support both meeting attendees and external team labels so nothing gets dropped."),
        ("Elena Vance", 680_000, 755_000, "How do teams organize calls across Sales, Solutions Engineering, and Onboarding?"),
        ("Alex Morgan", 755_000, 825_000, "Channels keep recordings grouped by function, and filters let reps narrow by date, host, or participant."),
        ("Marcus Reed", 825_000, 900_000, "What formats can we import if we already have VTT exports from historical customer calls?"),
        ("Alex Morgan", 900_000, 975_000, "You can upload WebVTT, JSON cues, or plain speaker-labeled text files and get structured notes immediately."),
        ("Samira Patel", 975_000, 1_050_000, "Do you support exporting notes into Markdown for our internal deal rooms?"),
        ("Alex Morgan", 1_050_000, 1_125_000, "Both Markdown and plain text exports are built right into the meeting header menu."),
        ("Elena Vance", 1_125_000, 1_200_000, "What does your security posture look like for a forty-seat pilot?"),
        ("Alex Morgan", 1_200_000, 1_275_000, "I'll send over our architecture overview and data retention policy right after this call."),
        ("Marcus Reed", 1_275_000, 1_350_000, "If Legal clears the DPA next week, we'd like to start a pilot with twelve sales reps."),
        ("Elena Vance", 1_350_000, 1_425_000, "Samira, can you coordinate the sample VTT transcripts so we can test the import flow?"),
        ("Samira Patel", 1_425_000, 1_500_000, "I will send three anonymized discovery transcripts over by Wednesday afternoon."),
        ("Alex Morgan", 1_500_000, 1_545_000, "Awesome. Let's schedule a thirty-minute technical validation session for next Tuesday."),
        ("Elena Vance", 1_545_000, 1_595_000, "Could we invite our RevOps lead so she can inspect CRM field mapping placeholders too?"),
        ("Alex Morgan", 1_595_000, 1_640_000, "Of course. We'll walk through what's live today and what's on the integrations roadmap."),
        ("Samira Patel", 1_640_000, 1_685_000, "Should we test both plain text and JSON exports during that validation session?"),
        ("Alex Morgan", 1_685_000, 1_725_000, "Yes, bringing one sample of each format will verify your exact historical archive."),
        ("Marcus Reed", 1_725_000, 1_750_000, "Tuesday morning works for me. Please send the calendar invite to Elena and me."),
        ("Samira Patel", 1_750_000, 1_770_000, "I'll loop in our IT lead as well so security questions get answered live."),
        ("Elena Vance", 1_770_000, 1_788_000, "Looking forward to testing the workspace with real customer calls."),
        ("Alex Morgan", 1_788_000, 1_800_000, "Thanks Elena, Marcus, and Samira. Expect the follow-up packet in your inbox this afternoon."),
    ]

    # 3. Reliability standup — Yesterday, ~15 min, Priya host (Shared with me), Engineering, desktop
    standup_lines = [
        ("Priya Shah", 0, 32_000, "Morning team, quick reliability standup. Let's check error budgets, SQLite backups, and API latency."),
        ("Devon Brooks", 32_000, 68_000, "API p95 latency stayed at 14 milliseconds overnight across all read endpoints."),
        ("Noah Kim", 68_000, 105_000, "I tested WAL mode and foreign key pragma enforcement on SQLite restarts—zero lock contention."),
        ("Alex Morgan", 105_000, 142_000, "Any updates on the 2 MB upload ceiling guard for malformed WebVTT files?"),
        ("Priya Shah", 142_000, 185_000, "Multipart uploads now reject files over 2 MB before writing to disk and return a clear 400 message."),
        ("Devon Brooks", 185_000, 225_000, "I also added explicit validation for overlapping cues so playback binary search stays deterministic."),
        ("Noah Kim", 225_000, 268_000, "One edge case we noticed: deleting a participant who still owns transcript lines."),
        ("Priya Shah", 268_000, 312_000, "That now returns HTTP 409 Conflict instead of orphaning segments or failing silently."),
        ("Alex Morgan", 312_000, 355_000, "And renaming a participant propagates cleanly to both speaker labels and action item labels?"),
        ("Devon Brooks", 355_000, 398_000, "Verified. Both speaker_label and assignee_label update inside the same transaction."),
        ("Noah Kim", 398_000, 442_000, "What about removing a participant who only appears as an action item assignee?"),
        ("Priya Shah", 442_000, 488_000, "Deleting that participant nulls assignee_id via SET NULL while preserving assignee_label for display."),
        ("Alex Morgan", 488_000, 535_000, "Clean. How are our startup environment checks looking for Docker and local dev?"),
        ("Devon Brooks", 535_000, 580_000, "Startup refuses in-memory SQLite outside tests and logs the resolved absolute path of app.db."),
        ("Noah Kim", 580_000, 628_000, "CORS origins are parsed from comma-separated environment config without hardcoded wildcards."),
        ("Priya Shah", 628_000, 660_000, "Let's add a regression test for meeting deletion cascade so every child table is verified."),
        ("Devon Brooks", 660_000, 692_000, "I will write the cascade and foreign-key integrity pytest suite today."),
        ("Noah Kim", 692_000, 720_000, "I will verify the Next.js rewrite health check against port 8000 after lunch."),
        ("Alex Morgan", 720_000, 745_000, "Did we check how empty search queries behave on the global search endpoint?"),
        ("Priya Shah", 745_000, 770_000, "Empty q returns an empty list cleanly without scanning the whole transcript table."),
        ("Devon Brooks", 770_000, 795_000, "And combined filters use SQLAlchemy AND predicates so search and channel filters compose cleanly."),
        ("Noah Kim", 795_000, 820_000, "I also checked that topic labels normalize to lowercase in SQLite and render in title case."),
        ("Alex Morgan", 820_000, 845_000, "What about regenerating curated summaries by mistake?"),
        ("Priya Shah", 845_000, 870_000, "Curated meetings return HTTP 400 with a clear message so hand-written notes are never overwritten."),
        ("Devon Brooks", 870_000, 880_000, "Everything is covered by isolated temporary SQLite fixtures in pytest."),
        ("Noah Kim", 880_000, 886_000, "I'll also run a full export check for both Markdown and plain text."),
        ("Priya Shah", 886_000, 891_000, "Great, let's check action item unassign behavior in PATCH as well."),
        ("Devon Brooks", 891_000, 895_000, "Already in the action item test case."),
        ("Alex Morgan", 895_000, 898_000, "Thanks everyone, let's keep the test suite green before feature freeze."),
        ("Priya Shah", 898_000, 900_000, "Standup complete. Ping me in Engineering if any edge cases come up."),
    ]

    # 4. Onboarding interview — Yesterday, ~40 min, Alex host, Interviews, notetaker
    # Longer transcript (34 lines) ideal for testing Find and Speaker Filter.
    interview_lines = [
        ("Alex Morgan", 0, 65_000, "Thanks for joining us today, Hannah. We're studying how new team leads ramp up using meeting transcripts."),
        ("Hannah Abbott", 65_000, 140_000, "Happy to help, Alex. Joining a fast-moving product org means missing two months of context on day one."),
        ("Carlos Vega", 140_000, 210_000, "When I onboarded last quarter, watching full hour-long recordings felt impossible."),
        ("Alex Morgan", 210_000, 280_000, "Walk me through your first week. How did you catch up on architectural decisions?"),
        ("Hannah Abbott", 280_000, 360_000, "I searched for terms like billing migration and pricing tier across past product syncs."),
        ("Hannah Abbott", 360_000, 440_000, "Reading the summary first gave me the high-level narrative, then I skimmed the chapters."),
        ("Carlos Vega", 440_000, 520_000, "What helped me most was filtering a transcript to just the engineering lead's comments."),
        ("Alex Morgan", 520_000, 595_000, "So speaker filtering wasn't just a nice-to-have—it helped you isolate technical rationale?"),
        ("Carlos Vega", 595_000, 675_000, "Exactly. In a six-person call, filtering to one speaker turns forty minutes into a two-minute read."),
        ("Hannah Abbott", 675_000, 750_000, "Also, seeing open action items attached to specific owners told me who actually owned each subsystem."),
        ("Alex Morgan", 750_000, 825_000, "Did you ever run into confusing speaker labels in imported transcripts?"),
        ("Hannah Abbott", 825_000, 905_000, "Sometimes Speaker 1 or Speaker 2 showed up until someone edited the participant list."),
        ("Carlos Vega", 905_000, 985_000, "When a participant name is updated, seeing that reflected across the whole transcript builds trust."),
        ("Alex Morgan", 985_000, 1_060_000, "How important is audio playback when the text transcript is already searchable?"),
        ("Hannah Abbott", 1_060_000, 1_140_000, "Crucial for nuance. Text misses hesitation or emphasis around risky deadlines."),
        ("Carlos Vega", 1_140_000, 1_220_000, "Being able to click a sentence, listen for ten seconds at 1.5x speed, and move on is ideal."),
        ("Alex Morgan", 1_220_000, 1_300_000, "Did you use keyboard shortcuts or mostly mouse scrubbing?"),
        ("Hannah Abbott", 1_300_000, 1_380_000, "Spacebar to pause while taking notes and arrow keys to hop back five seconds when I missed a phrase."),
        ("Carlos Vega", 1_380_000, 1_460_000, "And command-K global search when trying to remember which meeting covered a specific vendor."),
        ("Alex Morgan", 1_460_000, 1_540_000, "What about sharing insights with teammates after reviewing an old meeting?"),
        ("Hannah Abbott", 1_540_000, 1_620_000, "Copying a timestamped link directly to the segment or exporting a Markdown summary into Notion."),
        ("Carlos Vega", 1_620_000, 1_700_000, "If a summary was auto-generated instead of curated, I want to know immediately so I verify the quotes."),
        ("Alex Morgan", 1_700_000, 1_780_000, "That transparency is why we label extractive summaries explicitly and keep curated notes separate."),
        ("Hannah Abbott", 1_780_000, 1_860_000, "Love that distinction. Never pretend a heuristic is a human-verified executive brief."),
        ("Carlos Vega", 1_860_000, 1_940_000, "One small request: show total match count in the in-transcript find bar with next and previous arrows."),
        ("Alex Morgan", 1_940_000, 2_020_000, "Yes, cycling through matches and seeking the player to each matching line is on our core checklist."),
        ("Hannah Abbott", 2_020_000, 2_100_000, "Would you also surface topics as clickable tags or keep them as quick visual context?"),
        ("Alex Morgan", 2_100_000, 2_175_000, "Right now they give instant context in both library rows and the notepad summary pane."),
        ("Carlos Vega", 2_175_000, 2_250_000, "Before we wrap, I'll send over the onboarding checklist we used for our newest backend hire."),
        ("Hannah Abbott", 2_250_000, 2_325_000, "And I can share three sample onboarding queries to benchmark search relevance."),
        ("Alex Morgan", 2_325_000, 2_400_000, "Thank you both! These insights directly sharpen our search and playback experience."),
    ]

    # 5. Weekly 1:1 — 3 days ago, ~25 min, Jordan host (Shared with me), Product, notetaker
    one_on_one_lines = [
        ("Jordan Lee", 0, 55_000, "Hey Alex, thanks for hopping on our weekly 1:1. How are you feeling about the beta workload?"),
        ("Alex Morgan", 55_000, 118_000, "Feeling good overall, Jordan. Focusing tightly on the notepad sync kept scope healthy."),
        ("Jordan Lee", 118_000, 185_000, "Agreed. Cutting live transcription bots and keeping them as clean placeholders saved us weeks."),
        ("Taylor Brooks", 185_000, 250_000, "Joining briefly for the first ten minutes to align on user research synthesis before I drop."),
        ("Alex Morgan", 250_000, 320_000, "Thanks Taylor. Your onboarding interviews confirmed that speaker filters and find-in-transcript are must-haves."),
        ("Taylor Brooks", 320_000, 390_000, "I'll upload the remaining customer notes into the Interviews channel by Friday."),
        ("Jordan Lee", 390_000, 460_000, "Awesome. Alex, how are you prioritizing polish versus core interactions this week?"),
        ("Alex Morgan", 460_000, 535_000, "Core playback sync and CRUD persistence first, then visual spacing and keyboard shortcuts."),
        ("Jordan Lee", 535_000, 610_000, "Good call. Let's make sure every toast notification confirms saves, deletes, and clipboard copies."),
        ("Alex Morgan", 610_000, 685_000, "Already in the spec. Also keeping the sidebar light and quiet so the transcript stays readable."),
        ("Taylor Brooks", 685_000, 755_000, "One note from design critique: keep avatar colors consistent across library rows and transcript lines."),
        ("Alex Morgan", 755_000, 830_000, "We compute avatar colors deterministically from each participant's name so they never shift."),
        ("Jordan Lee", 830_000, 905_000, "Nice touch. Taylor, feel free to drop whenever you need to."),
        ("Taylor Brooks", 905_000, 960_000, "Thanks both! Catch you at tomorrow's design review."),
        ("Jordan Lee", 960_000, 1_045_000, "Now just us—any blockers on career growth or cross-team alignment?"),
        ("Alex Morgan", 1_045_000, 1_130_000, "Would love more pairing with Engineering on performance profiling once beta lands."),
        ("Jordan Lee", 1_130_000, 1_175_000, "I'll set up a bi-weekly architecture review with Priya starting next sprint."),
        ("Alex Morgan", 1_175_000, 1_215_000, "That would be great. Also I need to block Friday afternoon for writing release notes."),
        ("Jordan Lee", 1_215_000, 1_255_000, "Done. Protect that focus block and I'll handle stakeholder status updates."),
        ("Alex Morgan", 1_255_000, 1_295_000, "How should we structure the seeded demo data for new reviewers?"),
        ("Jordan Lee", 1_295_000, 1_335_000, "Keep dates relative to today so Today and Yesterday groups always show up immediately."),
        ("Alex Morgan", 1_335_000, 1_375_000, "Good point, and include two meetings hosted by teammates so Shared with me works out of the box."),
        ("Jordan Lee", 1_375_000, 1_410_000, "Yes, plus at least one uploaded meeting and one unmatched action item assignee."),
        ("Alex Morgan", 1_410_000, 1_445_000, "All of those edge cases are wired into the default seed script."),
        ("Jordan Lee", 1_445_000, 1_460_000, "Awesome. Any other items before we wrap up?"),
        ("Alex Morgan", 1_460_000, 1_472_000, "Just making sure the sidebar stays uncluttered on smaller screens."),
        ("Jordan Lee", 1_472_000, 1_482_000, "Agreed, the mobile sheet drawer handles that cleanly."),
        ("Alex Morgan", 1_482_000, 1_490_000, "Also, let's keep dark mode optional at the end of the checklist."),
        ("Alex Morgan", 1_490_000, 1_496_000, "Appreciate it, Jordan. I'll update my quarterly goals doc before our next 1:1."),
        ("Jordan Lee", 1_496_000, 1_500_000, "Sounds like a plan. Have a great rest of your afternoon!"),
    ]

    # 6. Advisory board excerpt — 5 days ago, ~12 min, Alex host, Uploads, upload
    advisory_lines = [
        ("Alex Morgan", 0, 36_000, "Sharing this uploaded excerpt from our quarterly product advisory board conversation."),
        ("Dr. Liam Chen", 36_000, 74_000, "The biggest opportunity in meeting intelligence is moving from passive archives to active workflows."),
        ("Rachel Green", 74_000, 112_000, "Teams don't want another dashboard of charts; they want fast retrieval and trustworthy action tracking."),
        ("Alex Morgan", 112_000, 148_000, "That's why we centered our design around the two-panel notepad rather than analytics widgets."),
        ("Dr. Liam Chen", 148_000, 188_000, "Make sure imported transcripts produce structured chapters and topics immediately without stalling."),
        ("Rachel Green", 188_000, 228_000, "Even a deterministic extractive pass gives immediate structure when users bring historical logs."),
        ("Alex Morgan", 228_000, 266_000, "Agreed. Transparency around how notes were generated also builds confidence."),
        ("Dr. Liam Chen", 266_000, 305_000, "Keep the upload flow forgiving for plain text, WebVTT, and JSON while rejecting broken timestamps clearly."),
        ("Rachel Green", 305_000, 344_000, "Clear validation messages save support time and prevent half-broken transcripts in the library."),
        ("Alex Morgan", 344_000, 384_000, "What export formats matter most to executive advisors?"),
        ("Rachel Green", 384_000, 424_000, "Clean Markdown for internal wikis and plain text for quick email digests."),
        ("Dr. Liam Chen", 424_000, 464_000, "Also keep participant management strict enough to protect transcript attribution."),
        ("Alex Morgan", 464_000, 504_000, "Yes, speakers with existing transcript lines cannot be accidentally deleted."),
        ("Rachel Green", 504_000, 544_000, "And renaming a speaker should clean up every attributed line automatically."),
        ("Dr. Liam Chen", 544_000, 568_000, "Finally, keep URLs shareable so someone can link directly to a timestamped moment."),
        ("Alex Morgan", 568_000, 592_000, "Deep linking with query parameters for timestamp and search term is already planned."),
        ("Rachel Green", 592_000, 616_000, "What about handling audio files versus transcript-only uploads?"),
        ("Alex Morgan", 616_000, 640_000, "Our playback hook runs on a monotonic clock even without an audio file, and switches to audio automatically when present."),
        ("Dr. Liam Chen", 640_000, 660_000, "Smart fallback. Reviewers can test seeking, speed controls, and pause/resume immediately."),
        ("Rachel Green", 660_000, 678_000, "Do you plan to support playback speed adjustments like 1.25x and 1.5x?"),
        ("Alex Morgan", 678_000, 694_000, "Yes, plus plus-or-minus fifteen second skip buttons and chapter tick marks on the seek bar."),
        ("Dr. Liam Chen", 694_000, 700_000, "Make sure clicking a chapter jumps straight to its start millisecond."),
        ("Alex Morgan", 700_000, 704_000, "Yes, chapter rows and seek-bar ticks both jump to chapter start_ms."),
        ("Rachel Green", 704_000, 708_000, "And what about copying a clean summary to the clipboard?"),
        ("Alex Morgan", 708_000, 711_000, "There's a one-click copy summary button right at the top of the notes pane."),
        ("Dr. Liam Chen", 711_000, 714_000, "What if a user uploads an empty or corrupted VTT file?"),
        ("Alex Morgan", 714_000, 716_000, "We reject it with HTTP 400 and a human-readable message without saving anything."),
        ("Rachel Green", 716_000, 718_000, "Send us the beta link once the workspace is live—we'd love to review the notepad flow."),
        ("Dr. Liam Chen", 718_000, 719_000, "Great direction overall. Keep the interface calm, fast, and uncluttered."),
        ("Alex Morgan", 719_000, 720_000, "Thank you both for the sharp guidance!"),
    ]

    return [
        {
            "title": "Q1 roadmap review",
            "started_at": today_base + timedelta(hours=1),
            "channel_slug": "product",
            "source": "notetaker",
            "participants": [
                {"name": "Alex Morgan", "email": "alex@example.com", "role": "host"},
                {"name": "Priya Shah", "email": "priya@example.com", "role": "guest"},
                {"name": "Jordan Lee", "email": "jordan@example.com", "role": "guest"},
                {"name": "Maya Lin", "email": "maya@example.com", "role": "guest"},
            ],
            "segments": _build_segments(roadmap_lines),
            "summary": {
                "overview": "The team aligned on the March 18 beta scope, locking the two-pane notepad layout, millisecond-accurate transcript sync, library filters, and Markdown/TXT exports.",
                "notes": "Priya confirmed the ingestion pipeline and integer millisecond timestamps are ready, with SQLite search returning snippets under 10 ms. Design finalized the two-pane layout with manual scroll lock and Sync recovery. Maya noted Sales asked whether curated notes and uploaded transcripts look distinct, and Priya confirmed free-text assignee labels for external follow-ups.",
                "source": "curated",
            },
            "key_points": [
                "March 18 beta targets library filtering, synced transcript playback, and action item CRUD.",
                "Manual scrolling inside the transcript pauses auto-follow and surfaces a Sync button.",
                "Action items support both linked participants and free-text labels for external teams.",
                "Uploaded transcripts display an Extractive summary badge and a Regenerate button.",
            ],
            "chapters": [
                {"title": "Beta scope & readiness", "start_ms": 0, "body": "Reviewed backend pipeline status, notepad layout readiness, and top customer feedback."},
                {"title": "Playback sync & scroll lock", "start_ms": 315_000, "body": "Defined millisecond precision, seek-on-click behavior, and manual scroll-lock recovery."},
                {"title": "Rollout timeline & library filters", "start_ms": 1_020_000, "body": "Walked through weekly milestones, library filters, and row actions."},
                {"title": "Action items, export & QA", "start_ms": 1_475_000, "body": "Covered custom assignee labels, Markdown/TXT export, responsive layout, and QA schedule."},
            ],
            "topics": ["roadmap", "beta", "playback sync", "action items", "export"],
            "action_items": [
                {"text": "Finalize row action menu with details drawer, copy link, rename, export, and delete", "assignee": "Jordan Lee", "completed": True, "source_start_ms": 1_205_000},
                {"text": "Add assignee dropdown with custom label input inside action item rows", "assignee": "Jordan Lee", "completed": False, "source_start_ms": 1_655_000},
                {"text": "Run full usability walkthrough across five seeded and uploaded transcripts", "completed": False, "due_date_text": "before beta", "due_date_status": "confirmed", "source_start_ms": 2_330_000},
                {"text": "Schedule design QA session for Thursday afternoon and share checklist", "assignee": "Jordan Lee", "completed": False, "due_date_text": "Thursday afternoon", "due_date_status": "confirmed", "source_start_ms": 2_430_000},
                {"text": "Publish API contract tests so frontend and backend stay aligned", "assignee": "Priya Shah", "completed": False, "source_start_ms": 2_525_000},
            ],
        },
        {
            "title": "Northstar discovery call",
            "started_at": today_base,
            "channel_slug": "sales",
            "source": "notetaker",
            "participants": [
                {"name": "Alex Morgan", "email": "alex@example.com", "role": "host"},
                {"name": "Elena Vance", "email": "elena@northstar.io", "role": "guest"},
                {"name": "Marcus Reed", "email": "marcus@northstar.io", "role": "guest"},
                {"name": "Samira Patel", "email": "samira@northstar.io", "role": "guest"},
            ],
            "segments": _build_segments(northstar_lines),
            "summary": {
                "overview": "Northstar's team discussed requirements for a prospective 12-rep pilot (pending Legal DPA clearance next week), focusing on keyword quote search, chapter jumping, historical VTT imports, and Markdown exports.",
                "notes": "Northstar currently loses customer quotes across docs and Slack threads and asked about security/pricing ownership tracking, importing existing VTT exports from historical calls, and assigning external team labels such as their Security Review desk.",
                "source": "curated",
            },
            "key_points": [
                "Account executives want keyword search with click-to-seek audio playback for renewal quotes.",
                "Northstar would like a 12-rep pilot next week if Legal clears the DPA (and asked about 40-seat security posture).",
                "Northstar asked about importing historical WebVTT, JSON, and plain-text transcripts.",
                "Samira asked about Markdown export for internal deal rooms; Alex confirmed Markdown and plain-text exports are supported.",
            ],
            "chapters": [
                {"title": "Current post-call pain points", "start_ms": 0, "body": "Discussed scattered follow-up notes and difficulty locating renewal quotes."},
                {"title": "Search, chapters & external assignees", "start_ms": 320_000, "body": "Demonstrated keyword match jumping and assigning items to external desks."},
                {"title": "VTT imports & Markdown export", "start_ms": 825_000, "body": "Covered importing historical VTT transcripts and exporting Markdown summaries."},
                {"title": "Security review & pilot next steps", "start_ms": 1_125_000, "body": "Aligned on architecture packet, sample transcripts, and Tuesday validation call."},
            ],
            "topics": ["discovery", "sales pilot", "vtt import", "security", "markdown"],
            "action_items": [
                {"text": "Send architecture overview and data retention policy to Northstar", "assignee": "Alex Morgan", "completed": True, "due_date_text": "right after this call", "due_date_status": "confirmed", "source_start_ms": 1_200_000},
                {"text": "Send three anonymized discovery transcripts for import testing", "assignee": "Samira Patel", "completed": False, "due_date_text": "by Wednesday afternoon", "due_date_status": "confirmed", "source_start_ms": 1_425_000},
                {"text": "Schedule 30-minute technical validation session for next Tuesday and send invite to Elena and Marcus", "assignee": "Alex Morgan", "completed": False, "due_date_text": "next Tuesday", "due_date_status": "confirmed", "source_start_ms": 1_500_000},
                {"text": "Loop in IT lead so security questions get answered live during validation", "assignee": "Samira Patel", "completed": False, "source_start_ms": 1_750_000},
            ],
        },
        {
            "title": "Reliability standup",
            "started_at": yesterday_base,
            "channel_slug": "engineering",
            "source": "desktop",
            "participants": [
                {"name": "Priya Shah", "email": "priya@example.com", "role": "host"},
                {"name": "Alex Morgan", "email": "alex@example.com", "role": "guest"},
                {"name": "Devon Brooks", "email": "devon@example.com", "role": "guest"},
                {"name": "Noah Kim", "email": "noah@example.com", "role": "guest"},
            ],
            "segments": _build_segments(standup_lines),
            "summary": {
                "overview": "Engineering reviewed API p95 latency (14 ms), SQLite foreign-key integrity rules, 2 MB upload enforcement, and participant rename/delete safeguards.",
                "notes": "Standup confirmed strict validation for overlapping transcript cues, HTTP 409 guards when removing speakers referenced by segments, and SET NULL preservation of assignee labels when unlinked.",
                "source": "curated",
            },
            "key_points": [
                "API p95 read latency held steady at 14 ms with SQLite foreign keys and WAL mode.",
                "Multipart uploads enforce a strict 2 MB limit and reject overlapping cues.",
                "Removing a speaker with transcript lines returns 409 Conflict; renaming updates labels.",
                "Startup checks refuse in-memory SQLite outside tests and log the resolved path of app.db.",
            ],
            "chapters": [
                {"title": "Latency & SQLite health", "start_ms": 0, "body": "Checked overnight p95 latency and SQLite pragma behavior."},
                {"title": "Upload limits & overlap validation", "start_ms": 105_000, "body": "Reviewed 2 MB ceiling and deterministic cue ordering checks."},
                {"title": "Participant integrity rules", "start_ms": 225_000, "body": "Confirmed 409 guard for speakers and label propagation on rename."},
                {"title": "Environment checks & testing", "start_ms": 488_000, "body": "Covered startup config checks and upcoming pytest cascade coverage."},
            ],
            "topics": ["reliability", "sqlite", "validation", "cors", "testing"],
            "action_items": [
                {"text": "Write cascade delete and foreign-key integrity pytest suite", "assignee": "Devon Brooks", "completed": False, "due_date_text": "today", "due_date_status": "confirmed", "source_start_ms": 660_000},
                {"text": "Verify Next.js rewrite health check against port 8000", "assignee": "Noah Kim", "completed": True, "due_date_text": "after lunch", "due_date_status": "confirmed", "source_start_ms": 692_000},
                {"text": "Run full export check for both Markdown and plain text", "assignee": "Noah Kim", "completed": False, "source_start_ms": 880_000},
            ],
        },
        {
            "title": "Onboarding interview",
            "started_at": yesterday_base + timedelta(hours=4),
            "channel_slug": "interviews",
            "source": "notetaker",
            "participants": [
                {"name": "Alex Morgan", "email": "alex@example.com", "role": "host"},
                {"name": "Hannah Abbott", "email": "hannah@example.com", "role": "guest"},
                {"name": "Carlos Vega", "email": "carlos@example.com", "role": "guest"},
            ],
            "segments": _build_segments(interview_lines),
            "summary": {
                "overview": "User interview with two recently onboarded leads showed that keyword search, speaker filtering, speed controls, and transparent summary provenance drive adoption.",
                "notes": "Participants emphasized that new hires rely on summaries and chapters before diving into specific speaker lines. They requested visible match counts with next/previous navigation in the find bar and clear labeling between curated and extractive notes.",
                "source": "curated",
            },
            "key_points": [
                "Speaker chips let new hires isolate one lead's technical rationale in seconds.",
                "In-transcript find with match counts and next/previous seek is essential.",
                "Keyboard shortcuts (Space, Left/Right, Cmd/Ctrl+K) speed up review.",
                "Labeling extractive summaries separately from curated briefs builds user trust.",
            ],
            "chapters": [
                {"title": "Ramping up with past transcripts", "start_ms": 0, "body": "Explored how new hires search prior syncs instead of watching full videos."},
                {"title": "Speaker filtering & attribution", "start_ms": 440_000, "body": "Discussed isolating key speakers and updating placeholder speaker names."},
                {"title": "Playback speed & keyboard navigation", "start_ms": 985_000, "body": "Covered 1.5x listening, Space/Arrow shortcuts, and global command search."},
                {"title": "Exporting, trust signals & find bar UX", "start_ms": 1_540_000, "body": "Reviewed timestamped sharing, extractive labels, and find match navigation."},
            ],
            "topics": ["onboarding", "user research", "speaker filter", "search", "ux"],
            "action_items": [
                {"text": "Send onboarding checklist used for newest backend hire", "assignee": "Carlos Vega", "completed": False, "source_start_ms": 2_175_000},
                {"text": "Share three sample onboarding queries to benchmark search relevance", "assignee": "Hannah Abbott", "completed": True, "source_start_ms": 2_250_000},
            ],
        },
        {
            "title": "Weekly 1:1",
            "started_at": three_days_ago,
            "channel_slug": "product",
            "source": "notetaker",
            "participants": [
                {"name": "Jordan Lee", "email": "jordan@example.com", "role": "host"},
                {"name": "Alex Morgan", "email": "alex@example.com", "role": "guest"},
                {"name": "Taylor Brooks", "email": "taylor@example.com", "role": "guest"},
            ],
            "segments": _build_segments(one_on_one_lines),
            "summary": {
                "overview": "Alex and Jordan reviewed beta scope discipline, research synthesis handoff from Taylor, consistent avatar colors, and upcoming engineering architecture pairing.",
                "notes": "Keeping live transcription bots as intentional placeholders protects the launch timeline. Jordan will establish a bi-weekly architecture review with Priya and cover stakeholder updates while Alex drafts release notes.",
                "source": "curated",
            },
            "key_points": [
                "Live transcription bots remain cleanly scoped as placeholders.",
                "Consistent deterministic avatar colors tie library rows to transcript lines.",
                "Taylor will upload remaining customer interview notes by Friday.",
                "Jordan will set up a bi-weekly architecture review with Priya starting next sprint.",
            ],
            "chapters": [
                {"title": "Beta scope & research handoff", "start_ms": 0, "body": "Aligned on scope discipline and Taylor's synthesis timeline."},
                {"title": "UI feedback & avatar consistency", "start_ms": 460_000, "body": "Reviewed toast feedback, quiet sidebar styling, and deterministic colors."},
                {"title": "Growth goals & focus time", "start_ms": 960_000, "body": "Planned engineering pairing and protected Friday afternoon release-note time."},
            ],
            "topics": ["one on one", "scope", "design critique", "release notes"],
            "action_items": [
                {"text": "Upload remaining customer notes into Interviews channel", "assignee": "Taylor Brooks", "completed": False, "due_date_text": "by Friday", "due_date_status": "confirmed", "source_start_ms": 320_000},
                {"text": "Set up bi-weekly architecture review with Priya", "assignee": "Jordan Lee", "completed": True, "due_date_text": "starting next sprint", "due_date_status": "confirmed", "source_start_ms": 1_130_000},
                {"text": "Block Friday afternoon for writing release notes", "assignee": "Alex Morgan", "completed": False, "due_date_text": "Friday afternoon", "due_date_status": "confirmed", "source_start_ms": 1_175_000},
                {"text": "Handle stakeholder status updates", "assignee": "Jordan Lee", "completed": False, "source_start_ms": 1_215_000},
                {"text": "Update quarterly goals doc before next 1:1", "assignee": "Alex Morgan", "completed": False, "due_date_text": "before our next 1:1", "due_date_status": "confirmed", "source_start_ms": 1_490_000},
            ],
        },
        {
            "title": "Advisory board excerpt",
            "started_at": five_days_ago,
            "channel_slug": "uploads",
            "source": "upload",
            "participants": [
                {"name": "Alex Morgan", "email": "alex@example.com", "role": "host"},
                {"name": "Dr. Liam Chen", "email": "liam@advisory.org", "role": "guest"},
                {"name": "Rachel Green", "email": "rachel@advisory.org", "role": "guest"},
            ],
            "segments": _build_segments(advisory_lines),
            "summary": {
                "overview": "Quarterly advisory board excerpt reinforced prioritizing fast retrieval, immediate heuristic structuring for uploads, strict transcript attribution, and shareable timestamp links.",
                "notes": "Advisors recommended keeping the workspace centered on the two-panel notepad rather than analytics charts, enforcing clear validation errors for malformed transcript imports, and supporting Markdown/TXT exports.",
                "source": "curated",
            },
            "key_points": [
                "Center the product on fast retrieval and action tracking rather than analytics.",
                "Provide immediate heuristic structure when users import TXT, VTT, or JSON files.",
                "Enforce strict speaker protection and clear import error messages.",
                "Support deep-linked timestamps and Markdown/TXT exports for executive sharing.",
            ],
            "chapters": [
                {"title": "Active post-meeting workflows", "start_ms": 0, "body": "Why retrieval and action tracking beat passive analytics dashboards."},
                {"title": "Upload validation & heuristics", "start_ms": 148_000, "body": "Designing deterministic structuring and clear timestamp error messages."},
                {"title": "Exports, attribution & deep links", "start_ms": 384_000, "body": "Covered Markdown/TXT export, speaker protection, and shareable URLs."},
            ],
            "topics": ["advisory", "uploads", "heuristics", "deep links"],
            "action_items": [
                {"text": "Send beta workspace link to advisory board once live for notepad review", "assignee": "Alex Morgan", "completed": False, "due_date_text": "once the workspace is live", "due_date_status": "tentative", "source_start_ms": 716_000},
            ],
        },
    ]


def seed_database(db: Session) -> bool:
    """Seed default user, channels, and six curated meetings if meetings table is empty.

    Returns True if meetings were seeded, False if existing meetings were preserved.
    """
    owner, channels_by_slug = ensure_default_user_and_channels(db)

    existing_count = db.scalar(select(func.count(Meeting.id))) or 0
    if existing_count > 0:
        db.commit()
        return False

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    specs = _curated_meetings_spec(now)

    for spec in specs:
        channel = channels_by_slug[spec["channel_slug"]]
        segments_spec = spec["segments"]
        duration_seconds = math.ceil(segments_spec[-1]["end_ms"] / 1000) if segments_spec else 0

        meeting = Meeting(
            owner_id=owner.id,
            channel_id=channel.id,
            title=spec["title"],
            started_at=spec["started_at"],
            duration_seconds=duration_seconds,
            language="en",
            source=spec["source"],
        )
        db.add(meeting)
        db.flush()

        participants_by_name: dict[str, Participant] = {}
        for p_spec in spec["participants"]:
            participant = Participant(
                meeting_id=meeting.id,
                name=p_spec["name"],
                email=p_spec.get("email"),
                role=p_spec.get("role", "guest"),
                avatar_color=avatar_color_for_name(p_spec["name"]),
            )
            db.add(participant)
            db.flush()
            participants_by_name[participant.name.lower()] = participant

        for seg in segments_spec:
            speaker = participants_by_name.get(seg["speaker"].lower())
            db.add(
                TranscriptSegment(
                    meeting_id=meeting.id,
                    speaker_id=speaker.id if speaker else None,
                    speaker_label=speaker.name if speaker else seg["speaker"],
                    start_ms=seg["start_ms"],
                    end_ms=seg["end_ms"],
                    text=seg["text"],
                    position=seg["position"],
                )
            )

        summary_spec = spec["summary"]
        db.add(
            Summary(
                meeting_id=meeting.id,
                overview=summary_spec["overview"],
                notes=summary_spec["notes"],
                source=summary_spec["source"],
                template="general",
            )
        )

        for idx, point_text in enumerate(spec["key_points"]):
            db.add(
                SummaryPoint(
                    meeting_id=meeting.id,
                    text=point_text,
                    position=idx,
                )
            )

        for idx, ch_spec in enumerate(spec["chapters"]):
            db.add(
                Chapter(
                    meeting_id=meeting.id,
                    title=ch_spec["title"],
                    start_ms=ch_spec["start_ms"],
                    body=ch_spec["body"],
                    position=idx,
                )
            )

        seen_topics: set[str] = set()
        topic_pos = 0
        for raw_topic in spec["topics"]:
            norm = normalize_topic(raw_topic)
            if not norm or norm in seen_topics:
                continue
            seen_topics.add(norm)
            db.add(
                Topic(
                    meeting_id=meeting.id,
                    label=norm,
                    position=topic_pos,
                )
            )
            topic_pos += 1

        for idx, item_spec in enumerate(spec["action_items"]):
            assignee_name = item_spec.get("assignee")
            assignee_label = item_spec.get("assignee_label")
            assignee = participants_by_name.get(assignee_name.lower()) if assignee_name else None
            completed = bool(item_spec.get("completed", False))
            db.add(
                ActionItem(
                    meeting_id=meeting.id,
                    assignee_id=assignee.id if assignee else None,
                    assignee_label=assignee.name if assignee else assignee_label,
                    text=item_spec["text"],
                    due_date=item_spec.get("due_date"),
                    due_date_text=item_spec.get("due_date_text"),
                    due_date_status=item_spec.get("due_date_status"),
                    commitment_status=item_spec.get("commitment_status", "confirmed"),
                    source_start_ms=item_spec.get("source_start_ms"),
                    completed=completed,
                    completed_at=now if completed else None,
                    position=idx,
                )
            )

    db.commit()
    logger.info("Seeded %d curated meetings into SQLite database.", len(specs))
    return True
