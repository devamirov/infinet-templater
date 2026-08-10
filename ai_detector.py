"""
AI-based placeholder detection for document templating.
Uses OpenAI (ChatGPT). Works for any document type (contracts, invoices, letters, CVs, etc.).
Returns (original_snippet, placeholder_label, entity_type) for consistency and grouping.
"""

import json
import os
import logging
from typing import List, Tuple, Optional, Dict, Any

logger = logging.getLogger(__name__)

# Env: OpenAI (1 key)
OPENAI_API_KEY_ENV = "OPENAI_API_KEY"

# Entity types for smart classification (used in prompt and parsing)
ENTITY_TYPES = (
    "person_name", "company", "organization", "email", "phone", "address",
    "date", "amount", "percentage", "job_title", "license_number", "registration_number",
    "signatory", "witness", "consultant", "client", "generic"
)

SYSTEM_PROMPT = """You are a document analyst. You receive the full text of a document. Your ONLY job: list EVERY piece of variable data that must be replaced so the document becomes a reusable template. Do NOT rewrite, paraphrase, or summarize the document. Do NOT generate a new document. You only list exact snippets to replace with placeholder labels. Replacement will be done by code on the original text.

Step 1: Infer the document type from context (e.g. contract, agreement, invoice, quotation, proposal, letter, certificate, report, form, application, resume/CV, purchase order, receipt, declaration, onboarding doc, HR file, legal notice, NDA, employment offer, lease, statement of work, scope document, client onboarding, internal/admin doc, or generic document).

Step 2: List EVERY variable value that should become a placeholder. For EACH item you must:
(a) Give the EXACT snippet as it appears in the document (same spelling, spacing, punctuation).
(b) Give a semantic placeholder label in square brackets, e.g. [Client Name], [Commencement Date], [Total Amount]. Use document context and nearby labels/headings to choose the best label. Prefer specific labels (e.g. [Client Email], [Witness Name]) over generic ones ([Email], [Name]). Use Title Case.
(c) Classify the entity type. Use exactly one of: person_name, company, organization, email, phone, address, date, amount, percentage, job_title, license_number, registration_number, signatory, witness, consultant, client, generic.

CRITICAL DETECTION RULES — follow these strictly:
1. MONETARY AMOUNTS WITH WRITTEN-OUT FORMS: When a numeric amount is followed by a parenthesized written-out form (e.g. "AED 1,420,400.00 (UAE Dirhams One Million Four Hundred Twenty Thousand and Four Hundred Only)"), list the ENTIRE combined string as ONE item — both numeric and written forms together. Never leave the written-out form unreplaced when the numeric part is replaced.
2. TABLE & SCHEDULE VALUES: Carefully scan ALL table cells and schedules. Payment tables, pricing tables, fee schedules, and milestone tables contain variable amounts. Detect EVERY numeric amount in table cells: monthly rates (e.g. "30,000/ Month"), annual totals (e.g. "360,000.00"), sub-totals, provisional sums, and grand totals. Give each a specific label based on its row context (e.g. [Social Media Monthly Fee], [SEO Annual Total], [Services Sub Total], [Media Buying Provisional Sum], [Contract Grand Total]).
3. COMPLETENESS: Every amount, rate, date, name, address, ID, email, phone, or reference number that would change between contracts must be replaced — not just headline values but every line item in tables, schedules, and appendices.
4. ADDRESSES: Include the full address string (from P.O. Box or building number through city/country).
5. JOB TITLES & ROLES: Titles appearing next to names (e.g. "Group Commercial & Contracts Manager") are variable — detect them.

Include every occurrence of: email addresses, phone numbers, physical addresses, website URLs; person names (signatories, contacts, witnesses, titled names); company/organization names; dates; monetary amounts (both numeric and written-out forms) and percentages; IDs, license numbers, invoice numbers, reference numbers; table cell values that are variable (amounts, rates); role-based labels and job titles.

Do NOT replace: section headings, field labels (e.g. "Phone:", "Email:"), generic terms ("Client", "30 days"), jurisdictional references (e.g. "Emirate of Abu Dhabi", "United Arab Emirates"), standard legal terms, or boilerplate language. Only variable data becomes placeholders.

If the SAME value appears multiple times in the document, list it ONCE with the best placeholder; the system will replace all occurrences consistently.

Return valid JSON only. Format:
{"replacements": [{"text": "exact snippet as in the document", "placeholder": "[Label]", "entity_type": "date"}]}
"text" must be EXACT. "entity_type" must be one of the types listed above."""


def _load_env():
    try:
        from pathlib import Path
        from dotenv import load_dotenv
        # Load from app root (same dir as this file) so it works under gunicorn
        env_path = Path(__file__).resolve().parent / ".env"
        load_dotenv(env_path)
        load_dotenv()  # fallback: cwd
    except ImportError:
        pass


def get_openai_key() -> Optional[str]:
    _load_env()
    return (os.getenv(OPENAI_API_KEY_ENV) or "").strip() or None


def _parse_ai_response(content: str) -> List[Dict[str, Any]]:
    """Parse AI JSON response into list of dicts with text, placeholder, entity_type."""
    content = (content or "").strip()
    if not content:
        return []
    # Strip markdown code block if present
    if "```" in content:
        start = content.find("```")
        end = content.find("```", start + 3)
        if end > start:
            content = content[start + 3 : end].strip()
        if content.lower().startswith("json"):
            content = content[4:].strip()
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        logger.warning("AI response is not valid JSON: %s", content[:200])
        return []
    repl = data.get("replacements")
    if not isinstance(repl, list):
        return []
    result = []
    valid_types = set(ENTITY_TYPES)
    for item in repl:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        placeholder = item.get("placeholder")
        if text is None:
            continue
        entity_type = (item.get("entity_type") or "generic").strip().lower().replace(" ", "_")
        if entity_type not in valid_types:
            entity_type = "generic"
        ph = (placeholder or "").strip() or "[Unknown]"
        result.append({
            "text": str(text).strip(),
            "original": str(text).strip(),
            "placeholder": ph,
            "entity_type": entity_type,
        })
    return result


def get_replacements_openai(doc_text: str) -> List[Dict[str, Any]]:
    """Use OpenAI (ChatGPT) to detect replacements. Returns list of dicts for consistency engine."""
    api_key = get_openai_key()
    if not api_key:
        logger.warning("OPENAI_API_KEY not set; .env may not be loaded")
        return []

    if not doc_text or not doc_text.strip():
        return []

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "Document text:\n\n" + doc_text[:120000]},
            ],
            temperature=0.1,
        )
        content = (resp.choices[0].message.content or "").strip()
        result = _parse_ai_response(content)
        logger.warning("OpenAI returned %d replacements", len(result))
        for r in result:
            logger.warning("  AI: %r -> %s (%s)", r.get("original"), r.get("placeholder"), r.get("entity_type"))
        return result
    except Exception as e:
        logger.warning("OpenAI request failed: %s", e)
        return []


def get_replacements_ai(doc_text: str, model: str) -> List[Dict[str, Any]]:
    """Use OpenAI for AI detection. Returns list of dicts (original, placeholder, entity_type)."""
    if model == "openai":
        return get_replacements_openai(doc_text)
    return []


# ---------------------------------------------------------------------------
# Manual / targeted detection
# ---------------------------------------------------------------------------

MANUAL_SYSTEM_PROMPT = """You are a document analyst. You receive the full text of a document AND a list of placeholder field names provided by the user. Your ONLY job: for EACH requested field, find the EXACT text snippet in the document that corresponds to it.

Rules:
1. Only detect fields that appear in the user's list — do NOT add extra fields.
2. For each field the user listed, locate the real value in the document text and return:
   (a) "text" — the EXACT snippet as it appears (same spelling, spacing, punctuation).
   (b) "placeholder" — the user's field name wrapped in square brackets and Title Case, e.g. [Client Name].
   (c) "entity_type" — classify using exactly one of: person_name, company, organization, email, phone, address, date, amount, percentage, job_title, license_number, registration_number, signatory, witness, consultant, client, generic.
3. If a field name maps to MULTIPLE distinct values (e.g. "Email" but there are two different emails), return a separate item for each, giving each a specific placeholder like [Client Email], [Consultant Email].
4. MONETARY AMOUNTS: when a numeric amount has an adjacent parenthesized written-out form, include the ENTIRE combined string as one "text" value.
5. If a requested field cannot be found in the document, skip it — do NOT invent values.
6. If the SAME value appears multiple times, list it ONCE; the system replaces all occurrences.

Return valid JSON only. Format:
{"replacements": [{"text": "exact snippet", "placeholder": "[Label]", "entity_type": "date"}]}
"text" must be EXACT."""


def get_replacements_openai_manual(
    doc_text: str, field_names: List[str]
) -> List[Dict[str, Any]]:
    """Use OpenAI to find ONLY the fields the user requested."""
    api_key = get_openai_key()
    if not api_key:
        logger.warning("OPENAI_API_KEY not set; .env may not be loaded")
        return []
    if not doc_text or not doc_text.strip() or not field_names:
        return []

    fields_str = "\n".join(f"- {f.strip()}" for f in field_names if f.strip())
    user_msg = (
        f"Requested placeholder fields:\n{fields_str}\n\n"
        f"Document text:\n\n{doc_text[:120000]}"
    )

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": MANUAL_SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.1,
        )
        content = (resp.choices[0].message.content or "").strip()
        result = _parse_ai_response(content)
        logger.warning("OpenAI manual returned %d replacements for %d fields",
                        len(result), len(field_names))
        return result
    except Exception as e:
        logger.warning("OpenAI manual request failed: %s", e)
        return []


def get_replacements_ai_manual(
    doc_text: str, field_names: List[str], model: str
) -> List[Dict[str, Any]]:
    """Manual/targeted AI detection — find only the user-specified fields."""
    if model == "openai":
        return get_replacements_openai_manual(doc_text, field_names)
    return []
