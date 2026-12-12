import hashlib

AVATAR_PALETTE = [
    "#6E49F2",
    "#0D9488",
    "#2563EB",
    "#D97706",
    "#DB2777",
    "#059669",
    "#7C3AED",
    "#E11D48",
]


def avatar_color_for_name(name: str) -> str:
    """Return a deterministic hex avatar color for a given display name."""
    cleaned = name.strip().lower()
    if not cleaned:
        return AVATAR_PALETTE[0]
    digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
    return AVATAR_PALETTE[digest[0] % len(AVATAR_PALETTE)]


def normalize_topic(label: str) -> str:
    """Normalize a topic label for storage."""
    return " ".join(label.strip().lower().split())


def display_topic(label: str) -> str:
    """Format a normalized topic label in title case for display."""
    return label.strip().title()
