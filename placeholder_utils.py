"""
Placeholder naming normalization for document templating.
Ensures bracket-style placeholders are title case, no duplicate spaces,
no trailing punctuation, and brackets are applied consistently.
Used by both AI output and user-edited labels.
"""

import re
from typing import Optional

# Category display names for UI grouping (entity_type -> label)
ENTITY_CATEGORY_LABELS = {
    "person_name": "People / Signatories / Witnesses",
    "company": "Parties / Companies",
    "organization": "Parties / Companies",
    "email": "Contact Details",
    "phone": "Contact Details",
    "address": "Addresses",
    "date": "Dates",
    "amount": "Financial Fields",
    "percentage": "Financial Fields",
    "job_title": "People / Signatories / Witnesses",
    "license_number": "Registration / License Info",
    "registration_number": "Registration / License Info",
    "signatory": "People / Signatories / Witnesses",
    "witness": "People / Signatories / Witnesses",
    "consultant": "People / Signatories / Witnesses",
    "client": "Parties / Companies",
    "generic": "Other Detected Fields",
}

# Fallback when entity_type is missing or unknown
DEFAULT_CATEGORY = "Other Detected Fields"


def normalize_placeholder_label(raw: str) -> str:
    """
    Normalize user or AI placeholder label to a clean title-case string
    suitable for display (without brackets). Use wrap_placeholder() for output.
    - Strip leading/trailing whitespace and brackets
    - Collapse multiple spaces to one
    - Title case
    - Remove trailing punctuation inside the label
    """
    if not raw or not isinstance(raw, str):
        return ""
    s = raw.strip()
    # Strip brackets if user typed them
    s = re.sub(r"^\s*\[\s*", "", s)
    s = re.sub(r"\s*\]\s*$", "", s)
    s = s.strip()
    if not s:
        return ""
    # Collapse multiple spaces
    s = re.sub(r"\s+", " ", s)
    # Remove trailing punctuation (period, comma, etc.) inside the name
    s = re.sub(r"[\s.,;:!?]+$", "", s)
    s = s.strip()
    if not s:
        return ""
    # Title case: capitalize first letter of each word
    s = s.title()
    return s


def wrap_placeholder(label: str) -> str:
    """Return bracket-style placeholder, e.g. [Client Name]."""
    normalized = normalize_placeholder_label(label)
    if not normalized:
        return ""
    return f"[{normalized}]"


def sanitize_placeholder_for_apply(raw: str) -> str:
    """
    Sanitize placeholder before applying to document.
    Returns bracket-wrapped placeholder or empty string if invalid.
    """
    normalized = normalize_placeholder_label(raw)
    if not normalized:
        return ""
    return f"[{normalized}]"


def get_category_label(entity_type: Optional[str]) -> str:
    """Return human-readable category for grouping in the editor."""
    if not entity_type:
        return DEFAULT_CATEGORY
    key = (entity_type or "").strip().lower().replace(" ", "_")
    return ENTITY_CATEGORY_LABELS.get(key, DEFAULT_CATEGORY)
