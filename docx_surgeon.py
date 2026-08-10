"""
Surgical DOCX text replacement — maximum structural fidelity.

Bypasses python-docx's save pipeline entirely. Opens the DOCX as a ZIP,
parses only word/document.xml with lxml, modifies w:t text nodes in place,
and writes a new ZIP where every other file is byte-identical to the original.

Empty runs are intentionally preserved so the run count matches the original.
Run formatting (w:rPr) is never touched — only w:t text content changes.
"""

import shutil
import zipfile
from pathlib import Path
from typing import List, Tuple, Union

from lxml import etree

WPML = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XMLSPACE = "{http://www.w3.org/XML/1998/namespace}space"

WR = f"{{{WPML}}}r"
WT = f"{{{WPML}}}t"
WP = f"{{{WPML}}}p"
WRPR = f"{{{WPML}}}rPr"
WTBLPR = f"{{{WPML}}}tblPr"
WTBLPPR = f"{{{WPML}}}tblpPr"


def _get_run_elements(p_el):
    """All w:r elements under a paragraph, including those inside w:hyperlink."""
    return p_el.findall(".//" + WR)


def _apply_replacements_to_element(p_el, replacement_log):
    """
    Apply text replacements across runs in a raw lxml <w:p> element.

    Maps every character to its source <w:t> node so the replacement text
    lands in the correct node and inherits that node's parent run formatting.
    All run elements are left in the tree — empty runs are preserved for
    structural fidelity.
    """
    run_elements = _get_run_elements(p_el)
    if not run_elements:
        return

    t_node_list = []
    texts = []
    for r_el in run_elements:
        for t_node in r_el.findall(WT):
            t_node_list.append(t_node)
            texts.append(t_node.text or "")

    if not t_node_list:
        return

    joined = "".join(texts)
    if not joined.strip():
        return

    char_tnode = []
    for ti, t in enumerate(texts):
        char_tnode.extend([ti] * len(t))

    sorted_log = sorted(replacement_log, key=lambda x: len(x[0]), reverse=True)

    joined_lower = joined.lower()
    matches: list = []
    for original, placeholder in sorted_log:
        start = 0
        orig_lower = original.lower()
        while True:
            idx = joined_lower.find(orig_lower, start)
            if idx == -1:
                break
            end = idx + len(original)
            if not any(idx < me and end > ms for ms, me, _ in matches):
                matches.append((idx, end, placeholder))
            start = idx + 1
    matches.sort(key=lambda x: x[0])

    if not matches:
        return

    new_texts = [""] * len(t_node_list)
    pos = 0
    for m_start, m_end, placeholder in matches:
        for ci in range(pos, m_start):
            if ci < len(char_tnode):
                new_texts[char_tnode[ci]] += joined[ci]
        if m_start < len(char_tnode):
            new_texts[char_tnode[m_start]] += placeholder
        pos = m_end

    for ci in range(pos, len(joined)):
        if ci < len(char_tnode):
            new_texts[char_tnode[ci]] += joined[ci]

    for i, t_node in enumerate(t_node_list):
        t_node.text = new_texts[i]
        if new_texts[i] and (new_texts[i][0] == " " or new_texts[i][-1] == " "):
            t_node.set(XMLSPACE, "preserve")


def _fix_floating_tables(tree):
    """Convert floating tables to inline by removing tblpPr positioning."""
    for tblPr in tree.iter(WTBLPR):
        tblpPr = tblPr.find(WTBLPPR)
        if tblpPr is not None:
            tblPr.remove(tblpPr)


def _normalize_log(replacement_log) -> List[Tuple[str, str]]:
    """Accept tuples, lists, or dicts and return clean (original, placeholder) pairs."""
    log: List[Tuple[str, str]] = []
    for item in replacement_log:
        if isinstance(item, dict):
            o = str(item.get("original") or item.get("text") or "").strip()
            p = str(item.get("placeholder") or "").strip()
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            o, p = str(item[0]).strip(), str(item[1]).strip()
        else:
            continue
        if o and p:
            log.append((o, p))
    return log


def surgical_replace(
    input_path: Union[str, Path],
    output_path: Union[str, Path],
    replacement_log,
) -> None:
    """
    Open a DOCX as a ZIP, modify only word/document.xml with the given
    replacement log, and write a new ZIP where every other file is
    byte-identical to the original.

    replacement_log: list of (original, placeholder) tuples or dicts.
    """
    input_path = Path(input_path)
    output_path = Path(output_path)

    log = _normalize_log(replacement_log)
    if not log:
        shutil.copy2(input_path, output_path)
        return

    with zipfile.ZipFile(str(input_path), "r") as zin:
        doc_xml_bytes = zin.read("word/document.xml")
        tree = etree.fromstring(doc_xml_bytes)

        _fix_floating_tables(tree)

        for p_el in tree.iter(WP):
            _apply_replacements_to_element(p_el, log)

        new_xml = etree.tostring(
            tree,
            xml_declaration=True,
            encoding="UTF-8",
            standalone=True,
        )

        with zipfile.ZipFile(str(output_path), "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == "word/document.xml":
                    zout.writestr(item, new_xml)
                else:
                    zout.writestr(item, zin.read(item.filename))
