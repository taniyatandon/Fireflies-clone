from app.models.meeting import Meeting
from app.utils.colors import display_topic


def format_timestamp_ms(ms: int) -> str:
    """Format integer milliseconds as MM:SS or HH:MM:SS."""
    total_seconds = max(0, ms // 1000)
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def format_duration_seconds(seconds: int) -> str:
    minutes, secs = divmod(max(0, seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m {secs}s" if secs else f"{minutes}m"
    return f"{secs}s"


def _format_action_item_meta(item) -> str:
    assignee = item.assignee.name if item.assignee else item.assignee_label
    parts: list[str] = []
    if assignee:
        parts.append(f"Assignee: {assignee}")
    if getattr(item, "due_date_text", None):
        status = getattr(item, "due_date_status", None)
        parsed = getattr(item, "due_date", None)
        if parsed:
            parts.append(f"Due: {item.due_date_text} ({parsed})")
        elif status in {"tentative", "unresolved"}:
            parts.append(f"Due: {item.due_date_text} ({status})")
        else:
            parts.append(f"Due: {item.due_date_text}")
    return f" *({'; '.join(parts)})*" if parts else ""


def _format_action_item_meta_txt(item) -> str:
    assignee = item.assignee.name if item.assignee else item.assignee_label
    parts: list[str] = []
    if assignee:
        parts.append(assignee)
    if getattr(item, "due_date_text", None):
        status = getattr(item, "due_date_status", None)
        parsed = getattr(item, "due_date", None)
        if parsed:
            parts.append(f"Due: {item.due_date_text} [{parsed}]")
        elif status in {"tentative", "unresolved"}:
            parts.append(f"Due: {item.due_date_text} [{status}]")
        else:
            parts.append(f"Due: {item.due_date_text}")
    return f" ({'; '.join(parts)})" if parts else ""


def export_meeting_markdown(meeting: Meeting) -> str:
    """Render a meeting, its notes, action items, and transcript as Markdown."""
    participants = ", ".join(p.name for p in meeting.participants) or "None"
    topics = ", ".join(display_topic(t.label) for t in meeting.topics) or "None"
    started_str = meeting.started_at.strftime("%Y-%m-%d %H:%M UTC")
    host = next((p.name for p in meeting.participants if p.role == "host"), None) or "Unknown"
    created_by = meeting.owner.name if meeting.owner else "Unknown"

    lines: list[str] = [
        f"# {meeting.title}",
        "",
        f"- **Date:** {started_str}",
        f"- **Duration:** {format_duration_seconds(meeting.duration_seconds)}",
        f"- **Channel:** {meeting.channel.name}",
        f"- **Created by:** {created_by}",
        f"- **Host:** {host}",
        f"- **Participants:** {participants}",
        f"- **Topics:** {topics}",
        "",
    ]

    if meeting.summary:
        lines.extend(
            [
                "## Overview",
                "",
                meeting.summary.overview,
                "",
            ]
        )
        if meeting.summary.notes:
            lines.extend(["## Notes", "", meeting.summary.notes, ""])

    if meeting.summary_points:
        lines.append("## Key Points")
        lines.append("")
        for point in meeting.summary_points:
            lines.append(f"- {point.text}")
        lines.append("")

    if meeting.chapters:
        lines.append("## Chapters")
        lines.append("")
        for chapter in meeting.chapters:
            lines.append(f"- **[{format_timestamp_ms(chapter.start_ms)}] {chapter.title}**: {chapter.body}")
        lines.append("")

    lines.append("## Action Items")
    lines.append("")
    if meeting.action_items:
        for item in meeting.action_items:
            mark = "x" if item.completed else " "
            lines.append(f"- [{mark}] {item.text}{_format_action_item_meta(item)}")
    else:
        lines.append("- No action items.")
    lines.append("")

    lines.append("## Transcript")
    lines.append("")
    for seg in meeting.segments:
        speaker = seg.speaker.name if seg.speaker else seg.speaker_label
        lines.append(f"**[{format_timestamp_ms(seg.start_ms)}] {speaker}:** {seg.text}")
    lines.append("")

    return "\n".join(lines)


def export_meeting_text(meeting: Meeting) -> str:
    """Render a meeting, its notes, action items, and transcript as plain text."""
    participants = ", ".join(p.name for p in meeting.participants) or "None"
    topics = ", ".join(display_topic(t.label) for t in meeting.topics) or "None"
    started_str = meeting.started_at.strftime("%Y-%m-%d %H:%M UTC")
    host = next((p.name for p in meeting.participants if p.role == "host"), None) or "Unknown"
    created_by = meeting.owner.name if meeting.owner else "Unknown"

    lines: list[str] = [
        meeting.title,
        "=" * len(meeting.title),
        f"Date: {started_str}",
        f"Duration: {format_duration_seconds(meeting.duration_seconds)}",
        f"Channel: {meeting.channel.name}",
        f"Created by: {created_by}",
        f"Host: {host}",
        f"Participants: {participants}",
        f"Topics: {topics}",
        "",
    ]

    if meeting.summary:
        lines.extend(["OVERVIEW", "--------", meeting.summary.overview, ""])
        if meeting.summary.notes:
            lines.extend(["NOTES", "-----", meeting.summary.notes, ""])

    if meeting.summary_points:
        lines.extend(["KEY POINTS", "----------"])
        for point in meeting.summary_points:
            lines.append(f"* {point.text}")
        lines.append("")

    if meeting.chapters:
        lines.extend(["CHAPTERS", "--------"])
        for chapter in meeting.chapters:
            lines.append(f"[{format_timestamp_ms(chapter.start_ms)}] {chapter.title} - {chapter.body}")
        lines.append("")

    lines.extend(["ACTION ITEMS", "------------"])
    if meeting.action_items:
        for item in meeting.action_items:
            mark = "[DONE]" if item.completed else "[OPEN]"
            lines.append(f"{mark} {item.text}{_format_action_item_meta_txt(item)}")
    else:
        lines.append("No action items.")
    lines.append("")

    lines.extend(["TRANSCRIPT", "----------"])
    for seg in meeting.segments:
        speaker = seg.speaker.name if seg.speaker else seg.speaker_label
        lines.append(f"[{format_timestamp_ms(seg.start_ms)}] {speaker}: {seg.text}")
    lines.append("")

    return "\n".join(lines)
