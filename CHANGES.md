# Template Cleaner – Changes Summary

This document summarizes the upgrades made to the AI document template-cleaner tool. The codebase was extended in place; no full rebuild was done.

---

## 1. Entity Consistency Engine

- **New module:** `entity_consistency.py`
- **Behavior:** Same exact value across the document maps to a single placeholder.
- **Implementation:** Document-level map `value -> placeholder`; duplicate values are grouped and one “best” placeholder is chosen (prefer longer / more specific).
- **Integration:** Used after AI or rule-based detection; output is a deduplicated list with one entry per unique value.

---

## 2. Smart Entity Classification

- **Updated:** `ai_detector.py`
- **Behavior:** Each AI-detected item has an `entity_type` (e.g. `person_name`, `company`, `date`, `amount`, `email`).
- **Prompt:** System prompt asks for `entity_type` per replacement; allowed types include person_name, company, email, phone, address, date, amount, percentage, job_title, license_number, signatory, witness, consultant, client, generic.
- **Rule-based:** `replacement.py` now exposes `get_all_replacements_as_dicts()` with inferred `entity_type` per pattern (date, email, phone, amount, etc.).

---

## 3. Occurrence Tracking

- **Behavior:** For each detected value, the number of occurrences in the document is computed (case-insensitive).
- **Implementation:** `entity_consistency.py` uses `_count_occurrences(doc_text, value)` and adds an `occurrences` field to each item.
- **UI:** Editor shows “Occurrences: N” per row.

---

## 4. Grouped Duplicate Detections in Editor

- **Behavior:** One row per unique value; occurrence count is shown on that row.
- **Implementation:** Consistency engine produces one entry per value; editor renders one row per entry with an “Occurrences” badge.

---

## 5. Safe Placeholder Editing

- **New module:** `placeholder_utils.py` with `normalize_placeholder_label()`, `wrap_placeholder()`, `sanitize_placeholder_for_apply()`.
- **Rules:** Title case, collapse spaces, strip brackets from user input, no trailing punctuation inside the label.
- **UI:** User edits the label only (e.g. “Client Name”); the app wraps it as `[Client Name]` for display and for the backend. Brackets typed by the user are stripped and re-applied.

---

## 6. Enable / Disable Per Detection

- **Behavior:** Each row has a checkbox. Unchecked = “Keep Original” (value is not replaced).
- **Implementation:** Backend `/apply-and-download` accepts an `enabled` flag per replacement and applies only enabled items (`_build_apply_log` in `app.py`).
- **UI:** Checkbox per row; disabled rows are visually muted (opacity, strikethrough).

---

## 7. Add Custom Placeholder

- **UI:** “+ Add Placeholder” button.
- **Behavior:** User enters “Detected value” (exact text to replace) and “Placeholder label”; the new item is appended with category “Other Detected Fields” and included in the replacement pipeline.

---

## 8. Editor Grouping by Category

- **Behavior:** Detected fields are grouped by category (e.g. Parties/Companies, People/Signatories, Dates, Financial Fields, Contact Details, Addresses, Registration/License, Other).
- **Implementation:** Backend returns `category` (from `placeholder_utils.ENTITY_CATEGORY_LABELS` by `entity_type`). Frontend groups rows by `category` and renders collapsible sections (click header to expand/collapse).

---

## 9. Search / Filter in Placeholder Editor

- **UI:** “Search placeholders...” input.
- **Behavior:** Live filter by detected value, placeholder name, or category (case-insensitive). List re-renders as the user types.

---

## 10. Document Preview + Highlight Verification

- **Behavior:** After “Apply Changes”, a “Preview Template” card shows the extracted text of the generated DOCX. Highlights are UI-only and are **not** written into the file.
- **Implementation:** Backend returns `preview_text` (from `_extract_doc_text_for_ai(output_path)` after apply). Frontend displays it in a scrollable area. Clicking a row highlights that placeholder’s text in the preview; “Previous” / “Next” move between multiple matches.
- **Important:** Highlights exist only in the browser; the downloaded DOCX has no highlight markup.

---

## 11. Preview Template Step Before Download

- **Flow:** Apply Changes → Preview Template (card with preview text) → Download Template → Clear Job.
- **Implementation:** “Apply Changes” calls `/apply-and-download`, which applies replacements, saves the template, and returns `download_filename` and `preview_text`. The preview card is shown; the download link is revealed so the user can review first, then download.

---

## 12. Button Flow / UX

- **Primary actions:** Apply Changes, Download Template (shown after apply).
- **Secondary:** Clear Job (styled as `btn-secondary` to reduce accidental use).
- **Copy:** “Apply Changes”, “Preview Template”, “Download Template”, “Clear Job”, “Detected Fields”, “Occurrences”, “Search placeholders...”, “Keep Original” (unchecked checkbox), “Replace with placeholder” (checked).

---

## 13. Placeholder Naming Normalization

- **Module:** `placeholder_utils.py`
- **Rules:** Title case, human-readable, bracket style only in final output, no duplicate spaces, no trailing punctuation inside the label. Sanitizer used on both AI output and user input before apply.

---

## 14. Robust AI + Rule-Based Hybrid

- **AI:** Handles context and semantic naming; returns items with `entity_type`.
- **Rule-based:** `replacement.py` patterns + `get_all_replacements_as_dicts()` with inferred types.
- **Consistency:** Both paths feed into `build_consistent_replacements()` for deduplication, occurrence counts, and a single placeholder per value.
- **Normalization:** All placeholders pass through `sanitize_placeholder_for_apply()` before being written to the DOCX.

---

## 15. Cross-Document Learning (Architecture-Ready)

- **Current:** Mapping and suggestion logic are separated: AI returns raw items → consistency layer → normalized list. Placeholder suggestion is in `ai_detector` and rule-based in `replacement`; both are consumed by the same pipeline.
- **Future:** A “memory” layer could sit between detection and consistency (e.g. reuse mappings like “ABC Media LLC” → “[Client Company]” across jobs) without changing the current API shape.

---

## 16. DOCX Structure Preservation

- **Unchanged:** Existing logic in `app.py` (`_apply_replacements_to_paragraph`, `apply_replacement_log_only`) is used. Replacements are applied across `w:t` nodes within paragraphs and table cells; runs and formatting are preserved. No new logic that would alter paragraphs, tables, or section structure was added.

---

## 17. Error Handling / Fallbacks

- **Preview:** If preview text extraction fails, an empty string is returned; the editor and download still work.
- **AI:** If the AI returns invalid or empty data, the process returns an empty replacement list; the user can add placeholders manually.
- **Apply:** If no enabled replacements, backend returns 400 with a clear message. No silent destructive replacements.
- **Validation:** Placeholders are sanitized before apply; invalid or empty labels are skipped.

---

## 18. UX Copy / Labeling

- **Labels:** “Detected Fields”, “Occurrences”, “Search placeholders...”, “Apply Changes”, “Preview Template”, “Download Template”, “Clear Job”.
- **Helper text:** e.g. “Highlights are only shown in preview to help verify detections. They are not included in the downloaded template.”

---

## 19. Code Quality

- **New/updated modules:** `placeholder_utils.py`, `entity_consistency.py`; changes in `ai_detector.py`, `replacement.py`, `app.py`, `templates/index.html`.
- **Responsibilities:** Placeholder normalization, entity consistency, occurrence counting, and category labels are in dedicated modules; app layer orchestrates and passes data to the frontend.

---

## 20. Deliverables

- **Backend:** Updated process and apply flow; consistency engine; placeholder utils; enabled filter; preview_text in apply response.
- **Editor UI:** Grouped list, enable/disable, occurrence count, safe placeholder input, search, Add Placeholder, collapsible categories.
- **Preview:** Preview card with text and row-based highlighting; Previous/Next for multiple matches.
- **Workflow:** Apply Changes → Preview Template → Download Template → Clear Job.
- **Placeholder normalization:** Centralized in `placeholder_utils.py`.
- **Comments:** Added where useful in new code.
- **Summary:** This file (CHANGES.md).
- **Limitations:** See below.

---

## Limitations and Assumptions

1. **Preview format:** Preview is plain text (paragraphs + table cell text concatenated). It does not reflect DOCX layout, fonts, or images; it is for verification of content and placeholders only.
2. **Highlighting:** Highlighting uses the placeholder text (e.g. `[Client Name]`) in the preview. If the same placeholder appears in a table or split across runs, the preview text may not match the DOCX exactly (e.g. whitespace), so some highlights may be approximate.
3. **Gemini:** Only the OpenAI model is wired; the UI has one option (ChatGPT). Gemini can be added later by extending `get_replacements_ai()` and the request payload.
4. **Cross-document learning:** Not implemented; only the structure is prepared (modular detection and mapping).
5. **Job restore:** Restored jobs use the last saved `replacementItems` (with categories and occurrences). Preview text is not stored; after restore the user can click “Apply Changes” again to regenerate preview and download.
6. **Add Placeholder:** “Add Placeholder” uses `prompt()` for quick input; no inline form or “select from preview” yet. The backend accepts any original/placeholder pair and applies it if enabled.
