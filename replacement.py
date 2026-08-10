"""
Modular placeholder replacement logic for document templating (regex fallback when AI is off).
Replaces high-confidence variable data (dates, emails, phones, amounts, etc.) so the output
stays identical to the original except for clean placeholders. Used for any document type.
Returns entity_type for grouping and consistency engine.
"""

import re
from typing import List, Tuple, Dict, Any

PLACEHOLDERS = {
    "client_name": "[Client Name]",
    "company_name": "[Company Name]",
    "effective_date": "[Effective Date]",
    "address": "[Address]",
    "phone": "[Phone Number]",
    "email": "[Email]",
    "website": "[Website]",
    "amount": "[Amount]",
    "reference_number": "[Reference Number]",
}

BLOCKLIST = frozenset({
    "Effective Date", "Client Name", "Company Name", "Phone Number", "Email",
    "Amount", "Reference Number", "Address",
    "Abu Dhabi", "Dubai", "Sharjah", "UAE", "United Arab Emirates",
    "Emirates", "Middle East", "Gulf",
    "Services Agreement", "Agreement", "Consultant", "Client", "Party",
    "Parties", "Section", "Appendix",
    "WHEREAS", "BETWEEN", "AND", "OR",
    "the Client", "the Consultant", "the Agreement", "the Parties",
    "Search Engine", "Digital Marketing", "First Floor", "Second Floor",
    "Ground Floor", "Office", "Building", "City",
    "Masdar City", "Incubator", "Economic license", "commercial license",
    "License number",
    "Public relations", "Digital PR", "CSR", "Media Buying", "Digital Media",
    "Royal", "Development",
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
    "Street", "Avenue", "Road", "Boulevard", "Lane", "Drive", "Court",
    "Way", "Place", "Box",
    "terms set", "set out", "terms set out", "Set Out", "Terms Set",
})

_MONTHS = (
    r"(?:January|February|March|April|May|June"
    r"|July|August|September|October|November|December)"
)


def _compile_patterns() -> List[Tuple[re.Pattern, str]]:
    """
    High-confidence patterns only.  Longer / more-specific patterns first
    so the substring filter in get_all_replacements keeps the best match.
    """
    return [
        # ── Dates ──
        (re.compile(rf"\d{{1,2}}(?:st|nd|rd|th)\s+{_MONTHS}\s+\d{{4}}"), PLACEHOLDERS["effective_date"]),
        (re.compile(rf"\d{{1,2}}\s+{_MONTHS}\s+\d{{4}}"), PLACEHOLDERS["effective_date"]),
        (re.compile(rf"{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}}"), PLACEHOLDERS["effective_date"]),
        (re.compile(r"\d{4}-\d{2}-\d{2}"), PLACEHOLDERS["effective_date"]),
        (re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}"), PLACEHOLDERS["effective_date"]),
        (re.compile(r"\d{1,2}\.\d{1,2}\.\d{2,4}"), PLACEHOLDERS["effective_date"]),

        # ── Email ──
        (re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"), PLACEHOLDERS["email"]),

        # ── Website URLs ──
        (re.compile(r"(?:https?://)?www\.[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s]*)?"), PLACEHOLDERS["website"]),

        # ── Phone ──
        (re.compile(r"\+?\d{1,3}[-.\s]?\(?\d{2,4}\)?[-.\s]?\d{2,4}[-.\s]?\d{2,4}(?:[-.\s]?\d{1,4})?"), PLACEHOLDERS["phone"]),
        (re.compile(r"\(\d{3}\)\s*\d{3}[-.\s]?\d{4}"), PLACEHOLDERS["phone"]),

        # ── Amounts (longer patterns first) ──
        # AED numeric + written-out form in parentheses
        (re.compile(r"\bAED[^\S\n]*[\d,]+(?:\.\d+)?[^\S\n]*\([^)]*(?:Dirham|Dollar|Pound|Euro)[^)]*\)", re.I), PLACEHOLDERS["amount"]),
        # AED + numeric (same line only — [^\S\n] = whitespace excluding newline)
        (re.compile(r"\bAED[^\S\n]+[\d,]+(?:\.\d+)?"), PLACEHOLDERS["amount"]),
        # Dollar sign
        (re.compile(r"\$\s*[\d,]+(?:\.\d{2})?"), PLACEHOLDERS["amount"]),
        # Trailing currency code
        (re.compile(r"[\d,]+(?:\.\d{2})?\s*(?:USD|EUR|GBP|CAD|AED)\b"), PLACEHOLDERS["amount"]),
        # Currency word
        (re.compile(r"[\d,]+(?:\.\d{2})?\s*(?:dollars?|dirhams?)", re.I), PLACEHOLDERS["amount"]),
        # Comma-formatted number  +  /Month  (e.g. "30,000/ Month")
        (re.compile(r"\b\d{1,3}(?:,\d{3})+(?:\.\d{2})?\s*/\s*Month\b", re.I), PLACEHOLDERS["amount"]),
        # Comma-formatted number with exactly 2 decimals (monetary)
        (re.compile(r"\b\d{1,3}(?:,\d{3})+\.\d{2}\b"), PLACEHOLDERS["amount"]),

        # ── Reference / licence numbers ──
        (re.compile(r"\b(?:Contract|Invoice|Ref|Reference)\s*#?\s*:?\s*[A-Za-z0-9-]{4,}\b"), PLACEHOLDERS["reference_number"]),
        (re.compile(r"\b[A-Z]{2,}-\d{4,}(?:-\d+)?\b"), PLACEHOLDERS["reference_number"]),
        (re.compile(r"\b(?:MC|CN)-?\s*\d{4,}\b"), PLACEHOLDERS["reference_number"]),

        # ── Addresses (longer patterns first) ──
        # P.O. Box + city + country
        (re.compile(
            r"P\.?O\.?\s*Box\s+\d+"
            r"(?:,?\s*(?:Abu Dhabi|Dubai|Sharjah|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))?"
            r"(?:,?\s*United Arab Emirates)?"
        ), PLACEHOLDERS["address"]),
        # Office/Suite/Unit + building/floor + city
        (re.compile(
            r"\b(?:Office|Suite|Unit)\s+\d+[A-Za-z]?,?\s*.{5,100}?"
            r"(?:Abu Dhabi|Dubai|Sharjah)"
            r"(?:\s*United Arab Emirates)?",
        ), PLACEHOLDERS["address"]),
        # Classic street address
        (re.compile(
            r"\d+\s+[A-Za-z0-9\s.,]+"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl)"
            r"[.,]?\s*(?:[A-Za-z\s.,]+)?"
        ), PLACEHOLDERS["address"]),
    ]


def _detect_companies_and_titled_names(text: str) -> List[Tuple[str, str]]:
    result: List[Tuple[str, str]] = []

    # 1. Company with suffix ("X LLC", "Y Inc.", "Z Ltd.")
    company_suffix = re.compile(
        r"\b([A-Za-z0-9 \t&.,'-]+?)\s+"
        r"(?:Inc\.?|Ltd\.?|LLC|L\.L\.C\.?|Corp\.?|Corporation|Co\.?)\b",
        re.I,
    )
    for m in company_suffix.finditer(text):
        name = m.group(0).strip()
        if name and name not in BLOCKLIST:
            result.append((name, "company_name"))

    # 2. Company by context ("Around theClock, a company established …")
    company_context = re.compile(
        r"([A-Za-z][A-Za-z0-9 \t&.,'-]+?)"
        r",\s*a\s+(?:company|firm|entity|partnership|business)"
        r"\s+(?:established|incorporated|organized|registered|formed)",
        re.I,
    )
    for m in company_context.finditer(text):
        name = m.group(1).strip()
        if name and name not in BLOCKLIST and len(name) > 2:
            result.append((name, "company_name"))

    # 3. Person name with title ("Mr. John Smith", "Ms. Jane Doe")
    #    [^\S\n]+ = whitespace excluding newlines, prevents matching across paragraphs
    titled = re.compile(
        r"\b(?:Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Prof\.?)"
        r"[^\S\n]+([A-Z][a-z]+(?:[^\S\n]+[A-Z][a-z]+){0,3})\b",
    )
    for m in titled.finditer(text):
        name = m.group(0).strip()
        if name and name not in BLOCKLIST:
            result.append((name, "client_name"))

    # 4. Person name after a label ("Name: Ali Hoteit", "Signed by: …")
    name_label = re.compile(
        r"(?:Name|Signed\s+by)\s*:\s+"
        r"([A-Z][a-z]+(?:[^\S\n]+[A-Z][a-z]+){0,3})\b",
    )
    for m in name_label.finditer(text):
        name = m.group(1).strip()
        if name and name not in BLOCKLIST and len(name) > 3:
            result.append((name, "client_name"))

    return result


# Map placeholder key to entity_type for rule-based detection
_PLACEHOLDER_TO_ENTITY = {
    "effective_date": "date",
    "email": "email",
    "website": "generic",
    "phone": "phone",
    "amount": "amount",
    "reference_number": "registration_number",
    "address": "address",
    "company_name": "company",
    "client_name": "person_name",
}


def get_all_replacements(text: str) -> List[Tuple[str, str]]:
    """
    Returns (original_value, placeholder) only for high-confidence fields.
    Blocklist ensures we never replace common legal/place/generic terms.
    Drops any replacement whose text is a substring of a longer one (avoids double-replace and noisy log).
    """
    log: List[Tuple[str, str]] = []
    seen: set = set()

    for pattern, placeholder in _compile_patterns():
        for m in pattern.finditer(text):
            val = m.group(0).strip()
            if not val or val in seen or val in BLOCKLIST:
                continue
            seen.add(val)
            log.append((val, placeholder))

    for orig, ptype in _detect_companies_and_titled_names(text):
        if not orig or orig in seen or orig in BLOCKLIST:
            continue
        seen.add(orig)
        ph = PLACEHOLDERS.get(ptype, "[Unknown]")
        log.append((orig, ph))

    # Keep only replacements that are not substrings of another (longer)
    # replacement — EXCEPT for amounts, which can appear independently in
    # table cells even when a longer "AED X.XX" version exists in body text.
    # The position-aware replacement engine handles overlaps correctly.
    log_sorted = sorted(log, key=lambda x: len(x[0]), reverse=True)
    filtered = []
    for orig, ph in log_sorted:
        if ph == PLACEHOLDERS["amount"]:
            filtered.append((orig, ph))
            continue
        if any(orig != other and orig in other for other, _ in log_sorted):
            continue
        filtered.append((orig, ph))
    return filtered


def get_all_replacements_as_dicts(text: str) -> List[Dict[str, Any]]:
    """
    Same as get_all_replacements but returns list of dicts with original, placeholder, entity_type
    for use with consistency engine and UI grouping.
    """
    raw = get_all_replacements(text)
    result = []
    for orig, ph in raw:
        # Infer entity_type from placeholder text (e.g. "[Effective Date]" -> date)
        entity_type = "generic"
        for key, etype in _PLACEHOLDER_TO_ENTITY.items():
            if PLACEHOLDERS.get(key) == ph:
                entity_type = etype
                break
        result.append({
            "original": orig,
            "text": orig,
            "placeholder": ph,
            "entity_type": entity_type,
        })
    return result


def apply_replacements(text: str, replacement_log: List[Tuple[str, str]]) -> str:
    """Apply in order of decreasing length to avoid partial overwrites."""
    sorted_log = sorted(replacement_log, key=lambda x: len(x[0]), reverse=True)
    result = text
    for original, placeholder in sorted_log:
        if original in result:
            result = result.replace(original, placeholder)
    return result


def process_text(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    """Main entry: detect only clear contract data, return (replaced_text, replacement_log)."""
    if not text or not text.strip():
        return text, []
    replacement_log = get_all_replacements(text)
    replaced = apply_replacements(text, replacement_log)
    return replaced, replacement_log
