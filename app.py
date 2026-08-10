"""
Universal document templater: upload DOCX or PDF, detect variable fields,
replace with placeholders, download a reusable template.
"""

import re as _re
import uuid
from pathlib import Path
from werkzeug.utils import secure_filename
from flask import Flask, request, jsonify, render_template, send_file

from docx import Document

from replacement import get_all_replacements_as_dicts
from ai_detector import get_replacements_ai, get_replacements_ai_manual
from entity_consistency import build_consistent_replacements
from placeholder_utils import sanitize_placeholder_for_apply
from docx_surgeon import surgical_replace

# -----------------------------------------------------------------------------
# Config
# -----------------------------------------------------------------------------
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB
app.config["UPLOAD_FOLDER"] = Path(__file__).resolve().parent / "uploads"
app.config["OUTPUT_FOLDER"] = Path(__file__).resolve().parent / "outputs"
ALLOWED_EXTENSIONS = {"docx", "pdf"}

for folder in (app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"]):
    folder.mkdir(parents=True, exist_ok=True)


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[-1].lower() in ALLOWED_EXTENSIONS


def _convert_pdf_to_docx(pdf_path: Path) -> Path:
    """Convert PDF to DOCX; return path to the created DOCX. Caller must delete it if temporary."""
    try:
        from pdf2docx import parse as pdf2docx_parse
    except ImportError:
        raise ValueError("PDF support requires the pdf2docx package. Install with: pip install pdf2docx")
    out_dir = app.config["UPLOAD_FOLDER"]
    docx_path = out_dir / f"_pdf_converted_{uuid.uuid4().hex[:12]}.docx"
    try:
        pdf2docx_parse(str(pdf_path), str(docx_path))
    except Exception as e:
        if docx_path.exists():
            docx_path.unlink(missing_ok=True)
        raise ValueError(f"PDF conversion failed: {e}") from e
    if not docx_path.is_file() or docx_path.stat().st_size == 0:
        docx_path.unlink(missing_ok=True)
        raise ValueError("PDF conversion produced an empty file.")
    return docx_path


def _ensure_docx(input_path: Path):
    """
    If input is DOCX, return (path, False). If PDF, convert to temp DOCX and return (docx_path, True).
    When the second value is True, caller should delete the returned path after use.
    """
    if input_path.suffix.lower() == ".docx":
        return input_path, False
    if input_path.suffix.lower() == ".pdf":
        docx_path = _convert_pdf_to_docx(input_path)
        return docx_path, True
    return input_path, False


def _extract_doc_text_for_ai(input_path: Path) -> str:
    """Extract full document text (paragraphs + table cells) for sending to AI."""
    doc = Document(input_path)
    parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    parts.append(cell.text)
    return "\n\n".join(parts)


def apply_replacement_log_only(input_path: Path, output_path: Path, replacement_log: list) -> None:
    """
    Apply a fixed replacement list to the document using surgical ZIP replacement.
    Only word/document.xml is modified; every other file in the DOCX archive
    stays byte-identical to the original.
    """
    surgical_replace(input_path, output_path, replacement_log)


# -----------------------------------------------------------------------------
# Hybrid detection helpers
# -----------------------------------------------------------------------------

def _extend_amount_matches(items, doc_text):
    """When a numeric amount is followed by a parenthesized written-out form
    in the document (e.g. 'AED 1,420,400.00 (UAE Dirhams ... Only)'),
    extend the original to include the full string so both forms are replaced."""
    if not doc_text:
        return items
    result = []
    for item in items:
        etype = (item.get("entity_type") or "").lower()
        orig = (item.get("original") or item.get("text") or "").strip()
        if etype == "amount" and orig:
            escaped = _re.escape(orig)
            pat = _re.compile(
                escaped
                + r"\s*\([^)]*(?:Dirham|Dollar|Pound|Euro|Rial|Rupee)s?[^)]*\)",
                _re.IGNORECASE,
            )
            m = pat.search(doc_text)
            if m:
                ext = m.group(0).strip()
                if ext != orig:
                    new_item = dict(item)
                    new_item["original"] = ext
                    new_item["text"] = ext
                    result.append(new_item)
                    continue
        result.append(item)
    return result


def _merge_with_rule_based(ai_items, doc_text):
    """Run the rule-based detector and add any entities the AI missed.
    Only exact-match originals are deduplicated; this keeps standalone table
    amounts even if a longer 'AED X' version was found by the AI."""
    rule_items = get_all_replacements_as_dicts(doc_text)
    if not rule_items:
        return ai_items

    ai_lower = {(i.get("original") or "").strip().lower() for i in ai_items}
    additions = []
    for ri in rule_items:
        ro = (ri.get("original") or "").strip().lower()
        if not ro or ro in ai_lower:
            continue
        additions.append(ri)
    return list(ai_items) + additions


# -----------------------------------------------------------------------------
# Routes
# -----------------------------------------------------------------------------
@app.route("/")
def index():
    resp = app.make_response(render_template("index.html"))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@app.route("/upload", methods=["POST"])
def upload():
    """Store uploaded file and return stored filename for processing."""
    if "file" not in request.files:
        return jsonify({"ok": False, "error": "No file in request."}), 400
    file = request.files["file"]
    if not file or file.filename == "":
        return jsonify({"ok": False, "error": "No file selected."}), 400
    if not allowed_file(file.filename):
        return jsonify({"ok": False, "error": "Only .docx and .pdf files are allowed."}), 400

    filename = secure_filename(file.filename)
    # Use unique name to avoid collisions and overwrites
    stem = Path(filename).stem
    ext = Path(filename).suffix.lower()
    unique = f"{stem}_{uuid.uuid4().hex[:8]}{ext}"
    path = app.config["UPLOAD_FOLDER"] / unique
    try:
        file.save(path)
    except Exception as e:
        return jsonify({"ok": False, "error": f"Save failed: {e}"}), 500

    if path.stat().st_size == 0:
        path.unlink(missing_ok=True)
        return jsonify({"ok": False, "error": "File is empty."}), 400

    return jsonify({"ok": True, "filename": unique})


@app.route("/process", methods=["POST"])
def process():
    """Process uploaded file and create template; return download link and replacement log."""
    data = request.get_json() or {}
    filename = data.get("filename")
    ai_model = (data.get("ai_model") or "").strip().lower()  # "openai" | ""
    manual_fields = data.get("manual_fields")  # list of field name strings, or None

    if not filename:
        return jsonify({"ok": False, "error": "Missing filename."}), 400

    safe = secure_filename(filename)
    if safe != filename:
        return jsonify({"ok": False, "error": "Invalid filename."}), 400

    input_path = app.config["UPLOAD_FOLDER"] / safe
    if not input_path.is_file():
        return jsonify({"ok": False, "error": "File not found. Please upload again."}), 404

    ext = input_path.suffix.lower().lstrip(".")
    if ext not in ("docx", "pdf"):
        return jsonify({"ok": False, "error": "Only .docx and .pdf files are supported."}), 400

    # For PDF, convert to DOCX first; then use the same DOCX pipeline.
    try:
        docx_path, temp_docx = _ensure_docx(input_path)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    doc_text = ""
    try:
        doc_text = _extract_doc_text_for_ai(docx_path)
    except Exception:
        doc_text = ""

    try:
        out_name = f"template_{Path(safe).stem}.docx"
        output_path = app.config["OUTPUT_FOLDER"] / out_name

        raw_items = []
        use_manual = isinstance(manual_fields, list) and len(manual_fields) > 0

        if use_manual:
            try:
                import logging
                log = logging.getLogger(__name__)
                log.warning("Process: MANUAL mode, %d fields, model=%s",
                            len(manual_fields), ai_model)
                raw_items = get_replacements_ai_manual(
                    doc_text, manual_fields, ai_model or "openai"
                )
                log.warning("Process: manual AI returned %d items", len(raw_items))
                raw_items = _extend_amount_matches(raw_items, doc_text)
            except Exception as e:
                return jsonify({"ok": False, "error": f"Manual AI processing failed: {e}"}), 500
        elif ai_model == "openai":
            try:
                import logging
                log = logging.getLogger(__name__)
                log.warning("Process: using AI model=%s", ai_model)
                raw_items = get_replacements_ai(doc_text, ai_model)
                if not raw_items and doc_text:
                    raw_items = []
                log.warning("Process: AI returned %d raw items", len(raw_items))
                raw_items = _extend_amount_matches(raw_items, doc_text)
                raw_items = _merge_with_rule_based(raw_items, doc_text)
                log.warning("Process: after hybrid merge %d items", len(raw_items))
            except Exception as e:
                return jsonify({"ok": False, "error": f"AI processing failed: {e}"}), 500
        else:
            try:
                raw_items = get_all_replacements_as_dicts(doc_text) if doc_text else []
            except Exception as e:
                return jsonify({"ok": False, "error": f"Detection failed: {e}"}), 500

        # Entity consistency: same value -> one placeholder, add occurrence counts
        consistent = build_consistent_replacements(raw_items, doc_text)
        replacement_log = [(d["original"], d["placeholder"]) for d in consistent]

        try:
            apply_replacement_log_only(docx_path, output_path, replacement_log)
        except Exception as e:
            return jsonify({"ok": False, "error": f"Apply failed: {e}"}), 500

        # Return rich list for editor: original, placeholder, entity_type, category, occurrences, enabled
        replacements_payload = []
        for d in consistent:
            replacements_payload.append({
                "original": d["original"],
                "placeholder": d["placeholder"],
                "entity_type": d.get("entity_type", "generic"),
                "category": d.get("category", "Other Detected Fields"),
                "occurrences": d.get("occurrences", 1),
                "enabled": d.get("enabled", True),
            })

        return jsonify({
            "ok": True,
            "download_filename": out_name,
            "replacements": replacements_payload,
            "preview_text": doc_text,
        })
    finally:
        if temp_docx and docx_path.exists():
            docx_path.unlink(missing_ok=True)


def _build_apply_log(replacements: list) -> list:
    """Build list of (original, placeholder) from request; only enabled, sanitized.
    If 'edited' is True, the placeholder is used as-is (user typed it).
    If 'edited' is False, brackets are applied via sanitize_placeholder_for_apply.
    """
    log = []
    for item in replacements:
        if not isinstance(item, dict):
            continue
        if item.get("enabled") is False:
            continue
        orig = (item.get("original") or item.get("text") or "").strip()
        ph_raw = (item.get("placeholder") or "").strip()
        if item.get("edited"):
            ph = ph_raw
        else:
            ph = sanitize_placeholder_for_apply(ph_raw)
        if not orig or not ph:
            continue
        log.append((orig, ph))
    return log


@app.route("/apply-and-download", methods=["POST"])
def apply_and_download():
    """Apply user-edited replacement list to the uploaded file; return download filename and preview text."""
    data = request.get_json() or {}
    filename = data.get("filename")
    replacements = data.get("replacements")
    if not filename:
        return jsonify({"ok": False, "error": "Missing filename."}), 400
    if not isinstance(replacements, list):
        return jsonify({"ok": False, "error": "Missing or invalid replacements list."}), 400

    safe = secure_filename(filename)
    if safe != filename:
        return jsonify({"ok": False, "error": "Invalid filename."}), 400

    input_path = app.config["UPLOAD_FOLDER"] / safe
    if not input_path.is_file():
        return jsonify({"ok": False, "error": "File not found. Please upload again."}), 404

    try:
        docx_path, temp_docx = _ensure_docx(input_path)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    replacement_log = _build_apply_log(replacements)
    if not replacement_log:
        if temp_docx and docx_path.exists():
            docx_path.unlink(missing_ok=True)
        return jsonify({"ok": False, "error": "No enabled replacements to apply."}), 400

    stem = Path(safe).stem
    out_name = f"template_{stem}_{uuid.uuid4().hex[:8]}.docx"
    output_path = app.config["OUTPUT_FOLDER"] / out_name

    try:
        apply_replacement_log_only(docx_path, output_path, replacement_log)
        preview_text = ""
        try:
            preview_text = _extract_doc_text_for_ai(output_path)
        except Exception:
            preview_text = ""
        if temp_docx and docx_path.exists():
            docx_path.unlink(missing_ok=True)
        return jsonify({
            "ok": True,
            "download_filename": out_name,
            "preview_text": preview_text,
        })
    except Exception as e:
        if temp_docx and docx_path.exists():
            docx_path.unlink(missing_ok=True)
        return jsonify({"ok": False, "error": f"Apply failed: {e}"}), 500


@app.route("/download/<filename>")
def download(filename):
    """Serve the generated template file."""
    safe = secure_filename(filename)
    if not safe:
        return "Invalid filename", 400
    path = app.config["OUTPUT_FOLDER"] / safe
    if not path.is_file():
        return "File not found", 404
    return send_file(path, as_attachment=True, download_name=safe)


# -----------------------------------------------------------------------------
# Run
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    app.run(debug=True, port=5000)
