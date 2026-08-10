"""
Entity consistency engine: same value -> same placeholder everywhere.
Groups exact duplicate values, counts occurrences, and normalizes
placeholder names into one per value (prefer most specific).
"""

import re
from typing import List, Tuple, Optional, Dict, Any
from placeholder_utils import sanitize_placeholder_for_apply, get_category_label

# Replacement item dict shape: original, placeholder, entity_type?, occurrences?, enabled?
# We add occurrences by scanning document text.


def _count_occurrences(doc_text: str, value: str) -> int:
    """Count how many times value appears in doc_text (case-insensitive)."""
    if not value or not doc_text:
        return 0
    pattern = re.escape(value)
    return len(re.findall(pattern, doc_text, re.IGNORECASE))


def _normalize_value_for_key(s: str) -> str:
    """Normalize for grouping (e.g. trim, so 'ABC LLC' and 'ABC LLC ' map together)."""
    return (s or "").strip()


def build_consistent_replacements(
    raw_items: List[Dict[str, Any]],
    doc_text: str,
) -> List[Dict[str, Any]]:
    """
    Build a document-level map: detected_value -> single placeholder.
    - Group exact duplicate values into one entry.
    - Prefer the most specific placeholder (longer / more semantic).
    - Count occurrences in doc_text for each unique value.
    - Sanitize placeholder names and assign category from entity_type.
    Returns list of dicts: original, placeholder, entity_type, category, occurrences, enabled=True.
    """
    # raw_items: list of { "text" or "original", "placeholder", "entity_type"? }
    value_to_best: Dict[str, Dict[str, Any]] = {}

    for item in raw_items:
        if not isinstance(item, dict):
            continue
        orig = (item.get("text") or item.get("original") or "").strip()
        if not orig:
            continue
        ph_raw = (item.get("placeholder") or "").strip()
        ph_sanitized = sanitize_placeholder_for_apply(ph_raw)
        if not ph_sanitized:
            ph_sanitized = "[Unknown]"
        entity_type = (item.get("entity_type") or "").strip() or "generic"
        key = _normalize_value_for_key(orig)

        existing = value_to_best.get(key)
        # Prefer more specific placeholder: longer label (without brackets) or keep first
        ph_label_len = len(ph_sanitized)
        if existing is None:
            value_to_best[key] = {
                "original": orig,
                "placeholder": ph_sanitized,
                "entity_type": entity_type,
                "category": get_category_label(entity_type),
                "enabled": True,
            }
        else:
            # If new placeholder is more specific (longer), use it
            if ph_label_len > len(existing.get("placeholder", "")):
                existing["placeholder"] = ph_sanitized
                existing["entity_type"] = entity_type
                existing["category"] = get_category_label(entity_type)

    # Add occurrence counts from document text
    for key, data in value_to_best.items():
        data["occurrences"] = _count_occurrences(doc_text, data["original"])

    return list(value_to_best.values())


def add_occurrence_counts(
    items: List[Dict[str, Any]],
    doc_text: str,
) -> List[Dict[str, Any]]:
    """Ensure each item has 'occurrences' key; add count from doc_text if missing."""
    result = []
    for item in list(items):
        d = dict(item) if isinstance(item, dict) else {}
        orig = (d.get("original") or d.get("text") or "").strip()
        if "occurrences" not in d and orig:
            d["occurrences"] = _count_occurrences(doc_text, orig)
        result.append(d)
    return result
