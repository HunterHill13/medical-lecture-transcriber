#!/usr/bin/env python3
"""
verify_slide_alignment.py: Mandatory Automated Alignment Verification Gate & Auto-Remediation Engine.
Prevents off-by-N slide shifts, dropped image-only slides, and content-index drift
by comparing raw extracted presentation slides with translated slides before Word document generation.

Supports:
1. Console and structured JSON diagnostic reporting (alignment_diagnostic_slides.json).
2. Actionable Remediation Hints for autonomous agent self-healing (up to 3-retry budget).
3. --auto-fix: automatically repairs missing slide gaps by injecting Student Review badges from raw presentation data.

Usage:
    uv run python verify_slide_alignment.py --raw raw_slides.json --translated translated_slides.json [--diagnostic-json report.json] [--auto-fix]
"""

import os
import sys
import re
import json
import argparse

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from text_utils import (
    extract_tokens,
    extract_substantive_tokens,
    is_allowed_parenthetical,
    is_ceremonial_slide,
    validate_cross_reference,
    normalize_for_matching,
    PERSIAN_PHARMA_INTERVENTIONS,
    PHARMA_SYNONYMS,
    evaluate_concept_overlap,
    has_ref_note_prefix,
    extract_clinical_facts,
    detect_inequality_polarity_reversals,
    detect_lecture_termination_slide,
    REF_NOTE_SUPPRESSION_WORD_THRESHOLD,
    COMBINED_DIGITS,
    sanitize_presentation_text,
    sanitize_latex_math,
    expand_bilingual_concepts
)

# Clause markers that indicate full English prose/sentences inside parentheses
CLAUSE_MARKERS = {
    "is", "are", "was", "were", "be", "been", "being",
    "can", "cannot", "cant", "could", "couldnt", "will", "wont", "would", "wouldnt",
    "shall", "should", "may", "might", "must",
    "have", "has", "had", "having",
    "when", "if", "that", "which", "who", "whom", "whose", "where", "while",
    "because", "although", "though", "since", "unless",
    "with", "from", "into", "onto", "under", "over", "through",
    "provide", "provides", "provided", "replace", "replaces", "replaced",
    "direct", "directed", "cause", "caused", "causing", "lead", "leads", "leading",
    "occur", "occurs", "occurred", "due"
}


def load_ref_corpus(ref_path):
    """Loads reference book text and chunks it for hallucination verification."""
    if not ref_path or not os.path.exists(ref_path):
        return []
    corpus_chunks = []
    if os.path.isfile(ref_path):
        try:
            with open(ref_path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
                paras = [p.strip() for p in text.split("\n\n") if p.strip()]
                for p in paras:
                    corpus_chunks.append({
                        "text": p,
                        "tokens": extract_tokens([p])
                    })
        except Exception:
            pass
    elif os.path.isdir(ref_path):
        for root, _, files in os.walk(ref_path):
            for file in files:
                if file.endswith((".txt", ".md", ".json")):
                    fp = os.path.join(root, file)
                    try:
                        with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                            text = f.read()
                            paras = [p.strip() for p in text.split("\n\n") if p.strip()]
                            for p in paras:
                                corpus_chunks.append({
                                    "text": p,
                                    "tokens": extract_tokens([p])
                                })
                    except Exception:
                        pass
    return corpus_chunks

MEDICAL_ACRONYM_COMPONENTS = {
    "pth": {"parathyroid", "hormone"},
    "tsh": {"thyroid", "stimulating", "hormone"},
    "acth": {"adrenocorticotropic", "hormone"},
    "fsh": {"follicle", "stimulating", "hormone"},
    "lh": {"luteinizing", "hormone"},
    "gh": {"growth", "hormone"},
    "prl": {"prolactin"},
    "adh": {"antidiuretic", "hormone", "vasopressin"},
    "t3": {"triiodothyronine"},
    "t4": {"thyroxine"},
    "htn": {"hypertension", "hypertensive"},
    "dm": {"diabetes", "mellitus"},
    "bp": {"blood", "pressure"},
    "hr": {"heart", "rate"},
    "rr": {"respiratory", "rate"},
    "chf": {"congestive", "heart", "failure"},
    "ckd": {"chronic", "kidney", "disease"},
    "copd": {"chronic", "obstructive", "pulmonary", "disease"},
    "mi": {"myocardial", "infarction"},
    "ecg": {"electrocardiogram", "electrocardiography"},
    "ekg": {"electrocardiogram", "electrocardiography"},
    "eeg": {"electroencephalogram"},
    "ct": {"computed", "tomography"},
    "mri": {"magnetic", "resonance", "imaging"},
    "pet": {"positron", "emission", "tomography"},
    "us": {"ultrasound", "ultrasonography"},
    "cxr": {"chest", "x-ray", "radiograph"},
    "cbc": {"complete", "blood", "count"},
    "esr": {"erythrocyte", "sedimentation", "rate"},
    "crp": {"c-reactive", "protein"},
    "ldl": {"low-density", "lipoprotein"},
    "hdl": {"high-density", "lipoprotein"},
    "vldl": {"very-low-density", "lipoprotein"},
    "tg": {"triglycerides", "triglyceride"},
    "bun": {"blood", "urea", "nitrogen"},
    "gfr": {"glomerular", "filtration", "rate"},
    "egfr": {"estimated", "glomerular", "filtration", "rate"},
    "ast": {"aspartate", "aminotransferase"},
    "alt": {"alanine", "aminotransferase"},
    "alp": {"alkaline", "phosphatase"},
    "ggt": {"gamma-glutamyl", "transferase"},
    "inr": {"international", "normalized", "ratio"},
    "pt": {"prothrombin", "time"},
    "ptt": {"partial", "thromboplastin", "time"},
    "aptt": {"activated", "partial", "thromboplastin", "time"},
    "abg": {"arterial", "blood", "gas"},
    "ards": {"acute", "respiratory", "distress", "syndrome"},
    "aki": {"acute", "kidney", "injury"},
    "uti": {"urinary", "tract", "infection"},
    "uri": {"upper", "respiratory", "infection"},
    "gerd": {"gastroesophageal", "reflux", "disease"},
    "ibd": {"inflammatory", "bowel", "disease"},
    "ibs": {"irritable", "bowel", "syndrome"},
    "sle": {"systemic", "lupus", "erythematosus"},
    "ra": {"rheumatoid", "arthritis"},
    "oa": {"osteoarthritis"},
    "ms": {"multiple", "sclerosis"},
    "als": {"amyotrophic", "lateral", "sclerosis"},
    "cva": {"cerebrovascular", "accident", "stroke"},
    "tia": {"transient", "ischemic", "attack"},
    "icp": {"intracranial", "pressure"},
    "csf": {"cerebrospinal", "fluid"},
    "dvt": {"deep", "vein", "thrombosis"},
    "pe": {"pulmonary", "embolism"},
    "pvd": {"peripheral", "vascular", "disease"},
    "pad": {"peripheral", "artery", "disease"},
    "cad": {"coronary", "artery", "disease"},
    "cabg": {"coronary", "artery", "bypass", "graft"},
    "pci": {"percutaneous", "coronary", "intervention"},
    "aed": {"automated", "external", "defibrillator"},
    "cpr": {"cardiopulmonary", "resuscitation"},
    "icu": {"intensive", "care", "unit"},
    "nicu": {"neonatal", "intensive", "care", "unit"},
    "picu": {"pediatric", "intensive", "care", "unit"},
    "er": {"emergency", "room"},
    "ed": {"emergency", "department"},
    "or": {"operating", "room"},
}

def validate_slide_schema(slide_dict, idx, available_slide_nums=None):
    """Validates structural types and required fields for a single translated slide without heavy external dependencies."""
    errs = []
    if not isinstance(slide_dict, dict):
        return [f"Slide item at index {idx} is not a valid JSON object/dict (got {type(slide_dict).__name__})"]
        
    s_num = slide_dict.get("slide_number")
    if s_num is None:
        errs.append(f"Slide item at index {idx}: missing required field 'slide_number'")
    elif not isinstance(s_num, int) or s_num <= 0:
        errs.append(f"Slide item at index {idx}: 'slide_number' must be a positive integer (got {s_num!r})")
        
    t_fa = slide_dict.get("title_fa")
    if t_fa is None:
        errs.append(f"Slide {s_num or idx}: missing required field 'title_fa'")
    elif not isinstance(t_fa, str):
        errs.append(f"Slide {s_num or idx}: 'title_fa' must be a string (got {type(t_fa).__name__})")
        
    t_en = slide_dict.get("title_en")
    if t_en is not None and not isinstance(t_en, str):
        errs.append(f"Slide {s_num or idx}: 'title_en' must be a string if provided (got {type(t_en).__name__})")
        
    bullets = slide_dict.get("bullets")
    if bullets is None:
        errs.append(f"Slide {s_num or idx}: missing required field 'bullets' (must be a list)")
    elif not isinstance(bullets, list):
        errs.append(f"Slide {s_num or idx}: 'bullets' must be a list (got {type(bullets).__name__})")
        
    spoken = slide_dict.get("spoken_lecture")
    if spoken is not None:
        if isinstance(spoken, list):
            if not all(isinstance(x, str) for x in spoken):
                errs.append(f"Slide {s_num or idx}: all items in 'spoken_lecture' list must be strings")
        elif not isinstance(spoken, str):
            errs.append(f"Slide {s_num or idx}: 'spoken_lecture' must be a string or list of strings (got {type(spoken).__name__})")
        
    if isinstance(bullets, list):
        for b_idx, b in enumerate(bullets):
            if isinstance(b, dict):
                if not isinstance(b.get("lead", ""), str) or not isinstance((b.get("text") or b.get("body") or ""), str):
                    errs.append(f"Slide {s_num or idx}, bullet {b_idx}: 'lead' and 'text' in bullet dict must be strings")
            elif isinstance(b, (tuple, list)):
                if len(b) != 2:
                    errs.append(f"Slide {s_num or idx}, bullet {b_idx}: tuple/list bullet must have exactly 2 elements [lead, text] (got {len(b)})")
                elif not all(isinstance(x, str) for x in b):
                    errs.append(f"Slide {s_num or idx}, bullet {b_idx}: tuple/list bullet items must be strings")
            elif not isinstance(b, str):
                errs.append(f"Slide {s_num or idx}, bullet {b_idx}: bullet must be a string, list/tuple of strings, or dict with 'lead' and 'text'")

    td = slide_dict.get("table_data")
    if td is not None:
        if isinstance(td, dict):
            if "headers" not in td or not isinstance(td["headers"], list):
                errs.append(f"Slide {s_num or idx}: 'table_data.headers' must be a list of strings")
            rows_or_items = td.get("rows") if "rows" in td else td.get("items")
            if rows_or_items is None or not isinstance(rows_or_items, list):
                errs.append(f"Slide {s_num or idx}: 'table_data.rows' (or 'items') must be a list")
        elif isinstance(td, (list, tuple)):
            if len(td) != 2 or not isinstance(td[0], list) or not isinstance(td[1], list):
                errs.append(f"Slide {s_num or idx}: 'table_data' list format must be [headers_list, rows_list]")
        else:
            errs.append(f"Slide {s_num or idx}: 'table_data' must be a dict with 'headers' and 'rows'/'items' or a 2-element list [headers, rows]")
        
    ref_note = slide_dict.get("ref_note")
    if ref_note is not None and not isinstance(ref_note, str):
        errs.append(f"Slide {s_num or idx}: 'ref_note' must be a string (got {type(ref_note).__name__})")
        
    for bool_field in ["is_ceremonial", "is_image_heavy", "is_image_only", "needs_student_review"]:
        val = slide_dict.get(bool_field)
        if val is not None and not isinstance(val, bool):
            errs.append(f"Slide {s_num or idx}: '{bool_field}' must be a boolean (got {type(val).__name__})")
            
    for str_field in ["section_title", "audio_time", "audio_time_range", "student_review_note"]:
        val = slide_dict.get(str_field)
        if val is not None and not isinstance(val, str):
            errs.append(f"Slide {s_num or idx}: '{str_field}' must be a string (got {type(val).__name__})")
            
    asegs = slide_dict.get("audio_segments")
    if asegs is not None:
        if not isinstance(asegs, list):
            errs.append(f"Slide {s_num or idx}: 'audio_segments' must be a list of segment dicts")
        else:
            prev_end = None
            for s_idx, seg in enumerate(asegs):
                if not isinstance(seg, dict) or "start" not in seg or "end" not in seg:
                    errs.append(f"Slide {s_num or idx}, segment {s_idx}: segment must be a dict with 'start' and 'end' seconds")
                    continue
                start = seg.get("start")
                end = seg.get("end")
                if isinstance(start, bool) or not isinstance(start, (int, float)):
                    errs.append(f"Slide {s_num or idx}, segment {s_idx}: 'start' must be numeric (got {start!r})")
                    continue
                if isinstance(end, bool) or not isinstance(end, (int, float)):
                    errs.append(f"Slide {s_num or idx}, segment {s_idx}: 'end' must be numeric (got {end!r})")
                    continue
                if start < 0:
                    errs.append(f"Slide {s_num or idx}, segment {s_idx}: 'start' ({start}) cannot be negative")
                if end < start:
                    errs.append(f"Slide {s_num or idx}, segment {s_idx}: 'end' ({end}) cannot be less than 'start' ({start})")
                if prev_end is not None and start < prev_end - 0.01:
                    errs.append(f"Slide {s_num or idx}, segment {s_idx}: 'start' ({start}) overlaps with previous segment end ({prev_end})")
                prev_end = max(prev_end if prev_end is not None else 0, end)

    crefs = slide_dict.get("cross_references")
    if crefs is not None:
        if not isinstance(crefs, list):
            errs.append(f"Slide {s_num or idx}: 'cross_references' must be a list")
        else:
            for c_idx, ref in enumerate(crefs):
                is_val, msg = validate_cross_reference(ref, available_slide_nums)
                if not is_val:
                    errs.append(f"Slide {s_num or idx}, cross_reference {c_idx}: {msg}")

    qa_list = slide_dict.get("qa_list")
    if qa_list is not None and not isinstance(qa_list, list):
        errs.append(f"Slide {s_num or idx}: 'qa_list' must be a list (got {type(qa_list).__name__})")
            
    return errs

def auto_fix_gaps(raw_db, trans_db, trans_path, total_slides):
    """Automatically repairs missing translated slide gaps by generating student review entries."""
    fixed = False
    for num in range(1, total_slides + 1):
        if num not in trans_db and num in raw_db:
            raw_item = raw_db[num]
            new_slide = {
                "slide_number": num,
                "title_fa": f"اسلاید {num}: نگاره / دیاگرام نیازمند بازبینی",
                "title_en": raw_item.get("title_raw") or raw_item.get("title") or f"Slide {num}",
                "is_image_only": True,
                "needs_student_review": True,
                "student_review_note": "این اسلاید در فایل خام ارائه صرفاً شامل نگاره، جدول یا دیاگرام بود و به طور خودکار جهت حفظ توالی صفحات به کادر اسلاید اضافه گردید.",
                "bullets": []
            }
            trans_db[num] = new_slide
            fixed = True
            
    if fixed:
        # Write back sorted
        sorted_trans = [trans_db[k] for k in sorted(trans_db.keys())]
        with open(trans_path, "w", encoding="utf-8") as f:
            json.dump(sorted_trans, f, ensure_ascii=False, indent=2)
        print(f"🔧 AUTO-FIX APPLIED: Repaired slide index gaps in '{trans_path}'.")
    return fixed

def _check_structural_extras(num: int, raw_item: dict, trans_item: dict, issues: list):
    """Checks table data presence and bullet structure across all slides, including ceremonial slides."""
    bullets = trans_item.get("bullets", [])
    if bullets and isinstance(bullets[0], str) and ":" not in bullets[0]:
        issues.append({
            "type": "FORMAT_ADVISORY",
            "error_type": "FORMAT_ADVISORY",
            "severity": "warning",
            "slide_number": num,
            "message": f"Slide {num}: Bullets are flat strings. Recommend using tuple (lead, text) or {{'lead': ..., 'text': ...}} for distinct bold headers."
        })
        
    raw_has_table = bool(
        raw_item.get("has_tables")
        or raw_item.get("has_image_table")
        or raw_item.get("has_table")
        or raw_item.get("table_data")
        or (isinstance(raw_item.get("tables"), list) and len(raw_item["tables"]) > 0)
    )
    has_tbl = bool(raw_has_table or trans_item.get("has_table"))
    td = trans_item.get("table_data") or trans_item.get("structured_tables") or trans_item.get("reference_tables")
    if isinstance(td, list) and len(td) >= 1 and isinstance(td[0], dict):
        td = td[0]

    # Check 3.1b: Synthetic Table Inflation Gate (Table Authenticity Law)
    # Strictly forbids fabricating synthetic 3-column tables for slides that do not contain native tables.
    if td and not raw_has_table and not trans_item.get("is_reference_table"):
        err_msg = (
            f"SYNTHETIC TABLE INFLATION at Slide {num}: Presentation slide contains NO native table in raw presentation or reference, "
            f"but synthetic 'table_data' was fabricated. Only slides with native tables in presentation or reference figures may use table_data. "
            f"Represent content as standard structured bullet points."
        )
        issues.append({
            "type": "SYNTHETIC_TABLE_INFLATION",
            "error_type": "SYNTHETIC_TABLE_INFLATION",
            "severity": "error",
            "slide_number": num,
            "message": err_msg,
            "remediation_action": f"Remove synthetic 'table_data' from Slide {num} and represent content as structured bullet points."
        })

    if has_tbl and not td:
        err_msg = f"MISSING TABLE DATA at Slide {num}: Presentation slide contains a structured or visual table, but 'table_data' is missing from translated_slides.json!"
        issues.append({
            "type": "MISSING_TABLE_DATA",
            "error_type": "MISSING_TABLE_DATA",
            "severity": "error",
            "slide_number": num,
            "message": err_msg,
            "remediation_action": "Provide complete 'table_data' with 'headers' and 'rows' for this table slide."
        })
    elif has_tbl and td:
        rows = []
        if isinstance(td, dict):
            rows = td.get("rows") or td.get("items", [])
        elif isinstance(td, (list, tuple)) and len(td) == 2:
            rows = td[1]
        if not rows:
            issues.append({
                "type": "INCOMPLETE_TABLE_TRANSCRIPTION",
                "error_type": "INCOMPLETE_TABLE_TRANSCRIPTION",
                "severity": "error",
                "slide_number": num,
                "message": f"INCOMPLETE TABLE at Slide {num}: 'table_data' has 0 rows! A structured or image table must contain all translated rows.",
                "remediation_action": "Populate 'table_data.rows' with all rows from the presentation table."
            })
        elif raw_item.get("has_image_table") and len(rows) < 2:
            issues.append({
                "type": "INCOMPLETE_TABLE_TRANSCRIPTION",
                "error_type": "INCOMPLETE_TABLE_TRANSCRIPTION",
                "severity": "error",
                "slide_number": num,
                "message": (f"INCOMPLETE TABLE TRANSCRIPTION at Slide {num}: Slide contains an image-based reference table (has_image_table: True), "
                            f"but 'table_data' contains only {len(rows)} row(s)! Image reference tables (Harrison/UpToDate) contain comprehensive classifications "
                            f"or clinical criteria and must not be reduced to a single stub row. Transcribe and translate all categories and rows."),
                "remediation_action": "Transcribe and translate 100% of rows and categories from the reference table image."
            })

def check_visual_asset_presence(num: int, raw_item: dict, trans_item: dict, img_dir: str = None) -> bool:
    """
    Checks if a visual asset (chart/diagram image) is available for the given slide.
    Checks:
    1. trans_item['img_path'] pointing to an existing file
    2. raw_item['img_path'] pointing to an existing file
    3. img_dir containing slide_{num:02d}.* or slide_{num:02d}_img.* or slide_{num}.*
    """
    for p in (trans_item.get("img_path"), raw_item.get("img_path")):
        if p and os.path.exists(p):
            return True
            
    if img_dir and os.path.isdir(img_dir):
        exts = ("png", "jpg", "jpeg", "wmf", "emf", "webp", "tiff", "tif", "bmp", "svg")
        prefixes = (f"slide_{num:02d}", f"slide_{num:03d}", f"slide_{num}_", f"slide_{num}.")
        try:
            for f in os.listdir(img_dir):
                fl = f.lower()
                if any(fl.startswith(p) for p in prefixes) and any(fl.endswith(f".{x}") for x in exts):
                    return True
        except Exception:
            pass
    return False

def check_slide_pair(raw_item: dict, trans_item: dict, trans_db: dict = None, allow_review: bool = False, img_dir: str = None) -> list[dict]:
    """
    Validates alignment, content fidelity, and hallucination bounds between a single raw slide and its translation.
    Returns a list of issue dictionaries:
    [
        {
            "type": str,
            "error_type": str,
            "severity": "error" | "warning",
            "slide_number": int,
            "message": str,
            "remediation_action": str (optional)
        }
    ]
    """
    issues = []
    try:
        raw_num = trans_item.get("slide_number") or raw_item.get("slide_number", 0)
        num = int(raw_num)
    except (ValueError, TypeError):
        num = 0

    raw_title = raw_item.get("title_raw", "") or raw_item.get("title", "")
    raw_lines = raw_item.get("text_lines", [])
    ocr_lines = raw_item.get("ocr_text_lines", [])
    raw_digital_lines = list(raw_lines)
    if raw_title and raw_title not in raw_digital_lines:
        raw_digital_lines.insert(0, raw_title)
    raw_digital_tokens = extract_substantive_tokens(raw_digital_lines)
    raw_ocr_tokens = extract_substantive_tokens(ocr_lines)
    raw_tokens = raw_digital_tokens.union(raw_ocr_tokens)
    raw_body_tokens = extract_substantive_tokens(list(raw_lines) + list(ocr_lines))
    
    trans_searchable = trans_item.get("title_en", "") + " " + trans_item.get("title_fa", "")
    trans_bullet_texts = []
    for b in trans_item.get("bullets", []):
        if isinstance(b, dict):
            b_txt = b.get("lead", "") + " " + (b.get("text") or b.get("body") or "")
            trans_searchable += " " + b_txt
            trans_bullet_texts.append(b_txt)
        elif isinstance(b, (tuple, list)):
            b_txt = " ".join(str(x) for x in b)
            trans_searchable += " " + b_txt
            trans_bullet_texts.append(b_txt)
        else:
            b_txt = str(b)
            trans_searchable += " " + b_txt
            trans_bullet_texts.append(b_txt)

    trans_table_texts = []
    td = trans_item.get("table_data") or trans_item.get("structured_tables") or trans_item.get("reference_tables")
    if isinstance(td, list) and len(td) >= 1 and isinstance(td[0], dict):
        td = td[0]
    if td:
        if isinstance(td, dict):
            headers = td.get("headers", [])
            for h in headers:
                if isinstance(h, str):
                    trans_searchable += " " + h
                    trans_table_texts.append(h)
            rows = td.get("rows") or td.get("items", [])
            for row in rows:
                if isinstance(row, dict):
                    if "text" in row and isinstance(row["text"], str):
                        trans_searchable += " " + row["text"]
                        trans_table_texts.append(row["text"])
                    if "cols" in row and isinstance(row["cols"], (list, tuple)):
                        for c in row["cols"]:
                            if isinstance(c, str):
                                trans_searchable += " " + c
                                trans_table_texts.append(c)
                elif isinstance(row, (list, tuple)):
                    for c in row:
                        if isinstance(c, str):
                            trans_searchable += " " + c
                            trans_table_texts.append(c)
                elif isinstance(row, str):
                    trans_searchable += " " + row
                    trans_table_texts.append(row)
        elif isinstance(td, (list, tuple)) and len(td) == 2:
            headers, rows = td
            if isinstance(headers, (list, tuple)):
                for h in headers:
                    if isinstance(h, str):
                        trans_searchable += " " + h
                        trans_table_texts.append(h)
            if isinstance(rows, (list, tuple)):
                for row in rows:
                    if isinstance(row, dict):
                        if "text" in row and isinstance(row["text"], str):
                            trans_searchable += " " + row["text"]
                            trans_table_texts.append(row["text"])
                        if "cols" in row and isinstance(row["cols"], (list, tuple)):
                            for c in row["cols"]:
                                if isinstance(c, str):
                                    trans_searchable += " " + c
                                    trans_table_texts.append(c)
                    elif isinstance(row, (list, tuple)):
                        for c in row:
                            if isinstance(c, str):
                                trans_searchable += " " + c
                                trans_table_texts.append(c)
                    elif isinstance(row, str):
                        trans_searchable += " " + row
                        trans_table_texts.append(row)

    trans_tokens = extract_tokens([trans_searchable])
    trans_bullet_tokens = extract_tokens(trans_bullet_texts)
    trans_table_tokens = extract_tokens(trans_table_texts)
    trans_body_tokens = trans_bullet_tokens.union(trans_table_tokens)

    body_common = evaluate_concept_overlap(raw_body_tokens, trans_body_tokens, " ".join(trans_bullet_texts + trans_table_texts))
    
    ceremonial = is_ceremonial_slide(trans_item) or is_ceremonial_slide(raw_item)
    has_tbl_content = bool(raw_item.get("has_tables") or raw_item.get("has_image_table") or trans_item.get("has_table") or trans_item.get("table_data"))
    is_image_heavy = bool(raw_item.get("is_image_heavy", False) or (raw_item.get("has_images", False) and len(raw_tokens) < 5))
    if has_tbl_content:
        is_image_heavy = False
    ocr_uncertain = bool(raw_item.get("ocr_uncertain", False))
    ocr_conf = float(raw_item.get("ocr_confidence", 0.0))
    has_image_text = bool(raw_item.get("has_image_text", False) and not ocr_uncertain and ocr_conf >= 0.60)
    if not has_image_text and len(ocr_lines) > 0 and not ocr_uncertain and ocr_conf >= 0.60:
        has_image_text = True

    has_visual_content = bool(
        raw_item.get("has_images") or 
        raw_item.get("has_charts") or 
        raw_item.get("has_smartart") or 
        raw_item.get("has_tables") or 
        raw_item.get("has_image_table") or
        raw_item.get("is_image_only")
    )
    is_pure_visual = bool(raw_item.get("is_pure_visual") or (not raw_tokens and has_visual_content and not has_image_text and not ocr_uncertain))
    
    if ceremonial:
        _check_structural_extras(num, raw_item, trans_item, issues)
        return issues
        
    # Check 3.0: Image Extraction Failure Diagnostic Warning
    if raw_item.get("image_extraction_error") or trans_item.get("image_extraction_error"):
        issues.append({
            "type": "IMAGE_EXTRACTION_FAILED",
            "error_type": "IMAGE_EXTRACTION_FAILED",
            "severity": "warning",
            "slide_number": num,
            "message": f"IMAGE EXTRACTION FAILED at Slide {num}: Embedded image extraction or rendering failed during presentation extraction. Visual inspection recommended.",
            "remediation_action": f"Inspect Slide {num} in presentation source or verify extracted slide image in image directory."
        })
        
    # Check 3.0.1: Visual Asset Presence Audit for Charts / Graphs
    if raw_item.get("has_charts") or raw_item.get("has_smartart"):
        has_asset = check_visual_asset_presence(num, raw_item, trans_item, img_dir=img_dir)
        if not has_asset:
            issues.append({
                "type": "VISUAL_ASSET_AUDIT",
                "error_type": "VISUAL_ASSET_AUDIT",
                "severity": "warning",
                "slide_number": num,
                "message": (f"VISUAL ASSET AUDIT at Slide {num}: Presentation slide contains a chart or graphical diagram (has_charts: True), "
                            f"but no resolved visual asset (img_path or slide_images file) was found! Ensure vector/WMF graphics are extracted and rasterized to PNG."),
                "remediation_action": f"Verify extraction of chart/diagram image for Slide {num} into slide_images and rasterize to PNG."
            })
        
    # Check 3.1: Phantom Content Hallucination Check for Pure Visual / Empty Raw Slides
    # Slides bearing OCR text (micrograph captions, diagram labels) are legitimate image-text slides, NOT pure visual.
    if is_pure_visual and not has_image_text:
        is_student_review = bool(trans_item.get("needs_student_review", False))
        trans_bullets = trans_item.get("bullets", [])
        if not is_student_review and len(trans_bullets) > 0:
            err_msg = (f"PHANTOM CONTENT HALLUCINATION at Slide {num}: Raw slide has ZERO text lines and ZERO OCR text (confirmed pure visual/graphic slide), "
                       f"but translated slide contains {len(trans_bullets)} fabricated bullets! "
                       f"Pure visual slides without text/captions must have bullets=[] unless marked with student review badge.")
            issues.append({
                "type": "PHANTOM_CONTENT_HALLUCINATION",
                "error_type": "PHANTOM_CONTENT_HALLUCINATION",
                "severity": "error",
                "slide_number": num,
                "message": err_msg,
                "remediation_action": f"Set bullets=[] for pure visual Slide {num} or provide needs_student_review: true."
            })
            return issues
            
    elif is_image_heavy:
        # Image-heavy slide: require title match or diagram note/explanation rather than blanket exemption
        raw_title = raw_item.get("title_raw", "")
        raw_title_tokens = extract_tokens([raw_title])
        title_overlap = raw_title_tokens.intersection(trans_tokens)
        has_desc = bool(trans_item.get("ref_note") or trans_item.get("spoken_lecture") or len(trans_tokens) >= 3)
        if not title_overlap and not has_desc:
            warn_msg = f"IMAGE-HEAVY SLIDE DEFICIENCY at Slide {num}: Visual slide with sparse text lacks both title match and diagram explanation!"
            issues.append({
                "type": "IMAGE_HEAVY_DEFICIENCY",
                "error_type": "IMAGE_HEAVY_DEFICIENCY",
                "severity": "warning",
                "slide_number": num,
                "message": warn_msg
            })
            
    elif raw_tokens:
        # Cross-Lingual Concept/Phrase Recall Evaluation (Strict Non-Generic)
        common = evaluate_concept_overlap(raw_tokens, trans_tokens, trans_searchable)

        recall_ratio = len(common) / max(1, len(raw_tokens))
        is_substantive_raw = len(raw_tokens) >= 4
        recall_failed = (recall_ratio < 0.50) if is_substantive_raw else (not common)

        if recall_failed:
            shift_detected = False
            if trans_db:
                for delta in [-2, -1, 1, 2]:
                    adj_num = num + delta
                    if adj_num in trans_db:
                        adj_trans = trans_db[adj_num]
                        adj_text = adj_trans.get("title_en", "") + " " + adj_trans.get("title_fa", "")
                        for b in adj_trans.get("bullets", []):
                            if isinstance(b, dict):
                                adj_text += " " + b.get("lead", "") + " " + b.get("text", "")
                            elif isinstance(b, (tuple, list)) and len(b) >= 2:
                                adj_text += " " + str(b[0]) + " " + str(b[1])
                            elif isinstance(b, (tuple, list)) and len(b) == 1:
                                adj_text += " " + str(b[0])
                            else:
                                adj_text += " " + str(b)
                        adj_tokens = extract_tokens([adj_text])
                        adj_common = raw_tokens.intersection(adj_tokens)
                        if len(adj_common) > len(common) and len(adj_common) >= 3:
                            err_msg = f"OFFSET SHIFT DETECTED at Slide {num}: Content from Raw Page {num} appears in Translated Slide {adj_num} (Shift: {delta:+d})! Common terms: {list(adj_common)[:4]}"
                            issues.append({
                                "type": "OFFSET_SHIFT",
                                "error_type": "OFFSET_SHIFT",
                                "severity": "error",
                                "slide_number": num,
                                "shifted_to": adj_num,
                                "offset_delta": delta,
                                "common_terms": list(adj_common)[:4],
                                "message": err_msg,
                                "remediation_action": f"Re-index translated slides starting from slide {num} with offset {-delta}."
                            })
                            shift_detected = True
                            break
            if not shift_detected:
                # Check for Remote Content Drift beyond +/- 2 window
                remote_candidates = []
                if trans_db:
                    for other_num, other_trans in trans_db.items():
                        if abs(other_num - num) > 2:
                            other_text = other_trans.get("title_en", "") + " " + other_trans.get("title_fa", "")
                            for b in other_trans.get("bullets", []):
                                if isinstance(b, dict):
                                    other_text += " " + b.get("lead", "") + " " + b.get("text", "")
                                elif isinstance(b, (tuple, list)):
                                    other_text += " " + " ".join(str(x) for x in b)
                                else:
                                    other_text += " " + str(b)
                            other_tokens = extract_tokens([other_text])
                            remote_common = raw_tokens.intersection(other_tokens)
                            if len(remote_common) > len(common) and len(remote_common) >= 3:
                                remote_candidates.append((other_num, remote_common))

                if remote_candidates:
                    r_num, r_common = remote_candidates[0]
                    err_msg = (f"REMOTE CONTENT DRIFT DETECTED at Slide {num}: Content from Raw Page {num} appears in "
                               f"Remote Translated Slide {r_num} (Distance: {r_num - num:+d})! Common terms: {list(r_common)[:4]}. "
                               f"Slide {num} only recalls {len(common)}/{len(raw_tokens)} concepts ({recall_ratio*100:.1f}%).")
                    issues.append({
                        "type": "REMOTE_CONTENT_DRIFT",
                        "error_type": "REMOTE_CONTENT_DRIFT",
                        "severity": "error",
                        "slide_number": num,
                        "remote_slide_number": r_num,
                        "distance": r_num - num,
                        "common_terms": list(r_common)[:4],
                        "message": err_msg,
                        "remediation_action": f"Re-anchor content belonging to Slide {num} back to Slide {num} instead of remote Slide {r_num}."
                    })
                elif len(common) == 0 or (not trans_item.get("title_en") and len(body_common) == 0):
                    err_msg = f"PARAMETRIC HALLUCINATION RISK at Slide {num}: Zero token overlap between Raw ({list(raw_tokens)[:5]}) and Translated ({list(trans_tokens)[:5]}). Ensure slide box contains literal translation of slide bullets, NOT ungrounded textbook prose!"
                    issues.append({
                        "type": "PARAMETRIC_HALLUCINATION_RISK",
                        "error_type": "PARAMETRIC_HALLUCINATION_RISK",
                        "severity": "error",
                        "slide_number": num,
                        "raw_tokens": list(raw_tokens)[:5],
                        "message": err_msg,
                        "remediation_action": f"Re-translate Slide {num} strictly from raw_slides.json text lines."
                    })
                else:
                    # Substantive Recall Deficiency (0 < recall_ratio < 0.50 on raw slide with >= 4 tokens)
                    missing_tokens = sorted(list(raw_tokens - common))
                    missing_digital = [t for t in missing_tokens if t in raw_digital_tokens]
                    missing_ocr = [t for t in missing_tokens if t in raw_ocr_tokens]
                    if len(missing_ocr) > len(missing_digital) and len(raw_ocr_tokens) > 0:
                        source_category = "missing_from_source_extraction"
                    else:
                        source_category = "missing_from_translation"

                    is_student_review = bool(trans_item.get("needs_student_review", False))
                    sev = "warning" if (is_student_review and allow_review) else "error"

                    err_msg = (f"SUBSTANTIVE SLIDE RECALL DEFICIENCY at Slide {num}: Raw slide contains {len(raw_tokens)} substantive concepts, "
                               f"but translated slide only recalls {len(common)} concepts ({recall_ratio*100:.1f}%), falling below the mandatory 50% threshold! "
                               f"Missing terms: {missing_tokens[:6]}. Source: {source_category}. "
                               f"Slide text must be a faithful translation of Raw Slide {num} without hallucination, audio-leakage, or enrichment.")
                    issues.append({
                        "type": "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY",
                        "error_type": "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY",
                        "severity": sev,
                        "slide_number": num,
                        "recall_ratio": round(recall_ratio, 3),
                        "required_threshold": 0.50,
                        "common_tokens": sorted(list(common)),
                        "missing_tokens": missing_tokens,
                        "source_category": source_category,
                        "missing_from_digital": missing_digital,
                        "missing_from_ocr": missing_ocr,
                        "message": err_msg,
                        "remediation_action": f"Translate missing substantive concepts {missing_tokens[:5]} directly from Raw Slide {num}."
                    })

        # Check 3.3.0: Table Completeness & Substantive Coverage Gate (Strict Diagnostic Preservation)
        if has_tbl_content and td:
            raw_table_tokens = set()
            if raw_item.get("has_image_table") or (raw_item.get("has_images") and ocr_lines):
                raw_table_tokens = raw_ocr_tokens
            elif raw_item.get("has_tables"):
                table_lines = [l for l in raw_lines if "|" in l or "\t" in l]
                if not table_lines:
                    table_lines = raw_lines
                raw_table_tokens = extract_substantive_tokens(table_lines)
            elif ocr_lines:
                raw_table_tokens = raw_ocr_tokens
            
            if len(raw_table_tokens) >= 4:
                table_common = evaluate_concept_overlap(raw_table_tokens, trans_table_tokens, " ".join(trans_table_texts))
                table_recall = len(table_common) / max(1, len(raw_table_tokens))
                if table_recall < 0.70:
                    missing_concepts = sorted(list(raw_table_tokens - table_common))[:8]
                    issues.append({
                        "type": "INCOMPLETE_TABLE_TRANSCRIPTION",
                        "error_type": "INCOMPLETE_TABLE_TRANSCRIPTION",
                        "severity": "error",
                        "slide_number": num,
                        "recall_ratio": round(table_recall, 3),
                        "required_threshold": 0.70,
                        "message": (f"INCOMPLETE TABLE TRANSCRIPTION at Slide {num}: Table substantive recall is {table_recall:.1%} "
                                    f"(threshold: 70.0%). Key table rows, subcategories, or diagnostic criteria were omitted or summarized away. "
                                    f"Uncovered table concepts: {missing_concepts}"),
                        "remediation_action": "Translate 100% of rows, subcategories, and parenthetical items in table_data without omitting clinical details."
                    })
            elif raw_item.get("has_image_table") and len(raw_table_tokens) == 0:
                td_rows = []
                if isinstance(td, dict):
                    td_rows = td.get("rows") or td.get("items", [])
                elif isinstance(td, (list, tuple)) and len(td) == 2:
                    td_rows = td[1]
                if len(td_rows) >= 2:
                    issues.append({
                        "type": "UNEXTRACTED_IMAGE_TABLE_OCR",
                        "error_type": "UNEXTRACTED_IMAGE_TABLE_OCR",
                        "severity": "warning",
                        "slide_number": num,
                        "message": (f"UNEXTRACTED IMAGE TABLE OCR at Slide {num}: Slide has has_image_table: True, but OCR extracted 0 text tokens. "
                                    f"Automated table recall evaluation was bypassed. Inspect slide image visually to ensure complete coverage."),
                        "remediation_action": f"Verify visual content of Slide {num} to ensure all rows in the image table are captured in table_data."
                    })

        # Check 3.3.0.1: Slide Numerical & Statistical Data Preservation Gate (SLIDE_NUMERICAL_DATA_OMISSION)
        # Mandates that quantitative clinical/statistical metrics (percentages, numerical ranges,
        # epidemiological ratios such as '5 in 10,000' or '0.5-2%', dosages, and lab measurements)
        # present in the raw presentation slide MUST be preserved in the translated slide bullets or tables.
        if not ceremonial and not is_pure_visual and raw_tokens:
            raw_combined_text = " ".join(raw_lines + ocr_lines)
            raw_facts = extract_clinical_facts(raw_combined_text)
            trans_combined_text = " ".join(trans_bullet_texts + trans_table_texts)
            trans_facts = extract_clinical_facts(trans_combined_text)

            omitted_critical_data = []

            # 1. Epidemiological Ratios & Prevalences (e.g. 5 in 10000, 3 in 10000, 2 in 10000)
            missing_ratios = raw_facts.get("ratios", set()) - trans_facts.get("ratios", set())
            for r in sorted(missing_ratios):
                omitted_critical_data.append(f"Ratio: {r}")

            # 2. Percentages (e.g. 2%, 7%, 80%)
            missing_pcts = raw_facts.get("percentages", set()) - trans_facts.get("percentages", set())
            for p in sorted(missing_pcts):
                omitted_critical_data.append(f"Percentage: {p}")

            # 3. Numeric Ranges (e.g. 0.5-2, 2-5, 1-7)
            missing_ranges = raw_facts.get("ranges", set()) - trans_facts.get("ranges", set())
            for rng in sorted(missing_ranges):
                omitted_critical_data.append(f"Range: {rng}")

            # 4. Dosages & Lab values
            for cat in ("dosages", "lab_values"):
                missing_items = raw_facts.get(cat, set()) - trans_facts.get(cat, set())
                for it in sorted(missing_items):
                    omitted_critical_data.append(f"{cat.rstrip('s')}: {it}")

            # 5. Cohort Ages (e.g. 40 y/o, 70 y/o)
            missing_ages = raw_facts.get("cohort_ages", set()) - trans_facts.get("cohort_ages", set())
            for a in sorted(missing_ages):
                omitted_critical_data.append(f"Cohort Age: {a}")

            # 6. Significant Population Numbers (>= 3 digits) not covered by matched ratios/percentages/ranges
            raw_nums = raw_facts.get("numbers", set())
            trans_nums = trans_facts.get("numbers", set())
            missing_nums = raw_nums - trans_nums
            matched_trans_all_digits = set(re.findall(r'\d+', sanitize_presentation_text(trans_combined_text).translate(COMBINED_DIGITS)))
            strictly_missing_nums = {n for n in missing_nums if n not in matched_trans_all_digits}
            for n in sorted(strictly_missing_nums):
                omitted_critical_data.append(f"Population Count: {n}")

            is_student_review = bool(trans_item.get("needs_student_review", False))
            if omitted_critical_data and not is_student_review:
                omission_str = ", ".join(omitted_critical_data[:6])
                if len(omitted_critical_data) > 6:
                    omission_str += f" (+{len(omitted_critical_data) - 6} more)"
                err_msg = (
                    f"SLIDE NUMERICAL DATA OMISSION at Slide {num}: Raw slide contains quantitative/statistical data "
                    f"({omission_str}) that was omitted or generalized in translated bullets! "
                    f"Medical study guides strictly require faithful preservation of epidemiological numbers, percentages, and clinical ratios."
                )
                issues.append({
                    "type": "SLIDE_NUMERICAL_DATA_OMISSION",
                    "error_type": "SLIDE_NUMERICAL_DATA_OMISSION",
                    "severity": "error",
                    "slide_number": num,
                    "message": err_msg,
                    "omitted_data": omitted_critical_data,
                    "remediation_action": f"Incorporate the omitted quantitative data ({omission_str}) verbatim into Slide {num} translated bullets or table."
                })

            # 7. Inequality Polarity Reversal Gate (INEQUALITY_POLARITY_REVERSAL)
            hard_revs, soft_revs = detect_inequality_polarity_reversals(
                raw_facts.get("inequalities", set()),
                trans_facts.get("inequalities", set()),
            )
            if hard_revs and not is_student_review:
                rev_str = "; ".join(hard_revs[:4])
                issues.append({
                    "type": "INEQUALITY_POLARITY_REVERSAL",
                    "error_type": "INEQUALITY_POLARITY_REVERSAL",
                    "severity": "error",
                    "slide_number": num,
                    "message": f"INEQUALITY POLARITY REVERSAL at Slide {num}: {rev_str}. Flipped < / > cutoff is a critical clinical error.",
                    "reversals": hard_revs,
                    "remediation_action": f"Fix the reversed inequality direction(s) ({rev_str}) in Slide {num} immediately.",
                })
            elif soft_revs and not is_student_review:
                rev_str = "; ".join(soft_revs[:4])
                issues.append({
                    "type": "INEQUALITY_POLARITY_REVERSAL",
                    "error_type": "INEQUALITY_POLARITY_REVERSAL",
                    "severity": "warning",
                    "slide_number": num,
                    "message": f"INEQUALITY BOUNDARY SHIFT at Slide {num}: {rev_str} (< vs <= or > vs >=).",
                    "reversals": soft_revs,
                })

        # Check 3.3.1: Anti-Clause Parentheses Gate (Strict Parenthetical Entity Enforcement)
        # Strictly forbids copying full English sentences, clauses, or long descriptive phrases into parentheses.
        # English in slide bullets is strictly reserved for concise proper names, drug names, and entity acronyms.
        for b_idx, b in enumerate(trans_item.get("bullets", [])):
            b_txt = ""
            if isinstance(b, dict):
                b_txt = b.get("lead", "") + " " + (b.get("text") or b.get("body") or "")
            elif isinstance(b, (tuple, list)):
                b_txt = " ".join(str(x) for x in b)
            else:
                b_txt = str(b)
            b_txt = sanitize_latex_math(b_txt)

            parentheticals = re.findall(r'[\(（]([^)）]+)[\)）]', b_txt)
            for p_str in parentheticals:
                p_clean = p_str.strip()
                en_words = re.findall(r'[A-Za-z]+', p_clean)
                if not en_words:
                    continue
                has_clause_marker = any(w.lower() in CLAUSE_MARKERS for w in en_words)
                has_sentence_punct = bool(re.search(r'[;\.]{1,}', p_clean) and len(en_words) >= 3)

                if len(en_words) > 5 or (len(en_words) >= 3 and has_clause_marker) or has_sentence_punct:
                    issues.append({
                        "type": "PARENTHETICAL_CLAUSE_VIOLATION",
                        "error_type": "PARENTHETICAL_CLAUSE_VIOLATION",
                        "severity": "error",
                        "slide_number": num,
                        "bullet_index": b_idx,
                        "parenthetical_content": p_clean[:80],
                        "word_count": len(en_words),
                        "message": (f"PARENTHETICAL CLAUSE VIOLATION at Slide {num}, Bullet {b_idx}: Bullet contains full English clause "
                                    f"or sentence in parentheses ('{p_clean[:60]}...'). Slide boxes must contain fluent Persian "
                                    f"academic translation; English is strictly restricted to concise proper names, drug names, and medical "
                                    f"entity acronyms (maximum 4-5 words, no verbs/clauses)."),
                        "remediation_action": "Remove English clause from parentheses and express the statement cleanly in Persian prose."
                    })
                elif not is_allowed_parenthetical(p_clean):
                    issues.append({
                        "type": "UNPROCESSED_ENGLISH_GLOSSARY_VIOLATION",
                        "error_type": "UNPROCESSED_ENGLISH_GLOSSARY_VIOLATION",
                        "severity": "error",
                        "slide_number": num,
                        "bullet_index": b_idx,
                        "parenthetical_content": p_clean[:80],
                        "word_count": len(en_words),
                        "message": (f"UNPROCESSED ENGLISH GLOSSARY VIOLATION at Slide {num}, Bullet {b_idx}: Bullet contains "
                                    f"un-translated routine English word or phrase in parentheses ('{p_clean[:60]}'). "
                                    f"Slide boxes must contain fluent Persian academic prose. Parenthetical English is strictly "
                                    f"restricted to clinical acronyms (e.g. PUD, GERD, PPI), official pharma interventions, "
                                    f"pathogens (e.g. H. pylori), or clinical values. Translate words like define, age, smoking into Persian prose."),
                        "remediation_action": "Remove English word from parentheses and translate cleanly into fluent Persian prose."
                    })

            # Check 3.3.1b: Unprocessed English Clause Violation (outside parentheses)
            # Strictly forbids leaving unparenthesized, un-translated English sentences or clauses directly in Persian bullets.
            unparenthesized_txt = re.sub(r'[\(（][^)）]+[\)）]', ' ', b_txt)
            raw_en_runs = re.findall(r'[A-Za-z]+(?:\s+[A-Za-z]+){3,}', unparenthesized_txt)
            for en_run in raw_en_runs:
                run_clean = en_run.strip()
                en_run_words = re.findall(r'[A-Za-z]+', run_clean)
                has_run_clause = any(w.lower() in CLAUSE_MARKERS for w in en_run_words)
                if len(en_run_words) >= 5 or (len(en_run_words) >= 4 and has_run_clause):
                    issues.append({
                        "type": "UNPROCESSED_ENGLISH_CLAUSE_VIOLATION",
                        "error_type": "UNPROCESSED_ENGLISH_CLAUSE_VIOLATION",
                        "severity": "error",
                        "slide_number": num,
                        "bullet_index": b_idx,
                        "raw_english_content": run_clean[:80],
                        "word_count": len(en_run_words),
                        "message": (f"UNPROCESSED ENGLISH CLAUSE VIOLATION at Slide {num}, Bullet {b_idx}: Bullet contains un-translated English "
                                    f"clause or phrase ('{run_clean[:60]}...') directly in Persian prose! Slide boxes must be fluent Persian "
                                    f"academic translations; raw English clauses cannot be left un-translated outside parentheses."),
                        "remediation_action": "Translate English clause into Persian prose rather than leaving raw English words in slide text."
                    })

        # Check 3.4: Source Exclusivity & Unsupported Slide Box Content Audit
        # Ensures translated slide box does not inject extensive ungrounded external technical concepts.
        num_digital = len(raw_item.get("text_lines", []))
        num_ocr = len(raw_item.get("ocr_text_lines", []))
        total_source_lines = max(1, num_digital + num_ocr)

        bullet_texts = []
        for b_idx, b in enumerate(trans_item.get("bullets", [])):
            if isinstance(b, dict):
                bullet_texts.append(b.get("lead", "") + " " + (b.get("text") or b.get("body") or ""))
                if "source_refs" in b:
                    srefs = b["source_refs"]
                    if not isinstance(srefs, list):
                        issues.append({
                            "type": "INVALID_SOURCE_REF",
                            "error_type": "INVALID_SOURCE_REF",
                            "severity": "warning",
                            "slide_number": num,
                            "message": f"Slide {num}: bullet 'source_refs' must be a list of identifiers (got {type(srefs).__name__})."
                        })
                    else:
                        for ref in srefs:
                            ref_valid = True
                            if isinstance(ref, int):
                                if ref < 0 or ref >= total_source_lines:
                                    ref_valid = False
                            elif isinstance(ref, str):
                                ref_clean = ref.strip()
                                if ":" in ref_clean:
                                    prefix, idx_str = ref_clean.split(":", 1)
                                    prefix = prefix.strip().lower()
                                    if idx_str.strip().isdigit():
                                        idx = int(idx_str.strip())
                                        if prefix in ("digital", "line") and (idx < 0 or idx >= max(1, num_digital)):
                                            ref_valid = False
                                        elif prefix == "ocr" and (idx < 0 or idx >= max(1, num_ocr)):
                                            ref_valid = False
                                elif ref_clean.isdigit():
                                    idx = int(ref_clean)
                                    if idx < 0 or idx >= total_source_lines:
                                        ref_valid = False
                            if not ref_valid:
                                issues.append({
                                    "type": "INVALID_SOURCE_REF_BOUNDS",
                                    "error_type": "INVALID_SOURCE_REF_BOUNDS",
                                    "severity": "warning",
                                    "slide_number": num,
                                    "message": f"Slide {num}: bullet {b_idx + 1} source_ref '{ref}' is out of bounds (digital lines: {num_digital}, ocr lines: {num_ocr})."
                                })
                            else:
                                # Semantic provenance verification: resolve referenced line text
                                line_text = ""
                                if isinstance(ref, int):
                                    all_lines = raw_item.get("text_lines", []) + raw_item.get("ocr_text_lines", [])
                                    if 0 <= ref < len(all_lines):
                                        line_text = all_lines[ref]
                                elif isinstance(ref, str):
                                    ref_clean = ref.strip()
                                    if ":" in ref_clean:
                                        prefix, idx_str = ref_clean.split(":", 1)
                                        prefix = prefix.strip().lower()
                                        if idx_str.strip().isdigit():
                                            idx = int(idx_str.strip())
                                            if prefix in ("digital", "line") and 0 <= idx < len(raw_item.get("text_lines", [])):
                                                line_text = raw_item.get("text_lines", [])[idx]
                                            elif prefix == "ocr" and 0 <= idx < len(raw_item.get("ocr_text_lines", [])):
                                                line_text = raw_item.get("ocr_text_lines", [])[idx]
                                    elif ref_clean.isdigit():
                                        idx = int(ref_clean)
                                        all_lines = raw_item.get("text_lines", []) + raw_item.get("ocr_text_lines", [])
                                        if 0 <= idx < len(all_lines):
                                            line_text = all_lines[idx]

                                if line_text:
                                    line_tokens = extract_tokens([line_text])
                                    b_text = b.get("lead", "") + " " + (b.get("text") or b.get("body") or "")
                                    b_tokens = extract_tokens([b_text])
                                    line_expanded = set(line_tokens)
                                    for lt in line_tokens:
                                        lt_l = lt.lower()
                                        if lt_l in MEDICAL_ACRONYM_COMPONENTS:
                                            line_expanded.update(MEDICAL_ACRONYM_COMPONENTS[lt_l])
                                        for acr, words in MEDICAL_ACRONYM_COMPONENTS.items():
                                            if lt_l in words:
                                                line_expanded.add(acr)
                                    overlap = b_tokens.intersection(line_expanded)
                                    if line_tokens and not overlap:
                                        issues.append({
                                            "type": "UNGROUNDED_SOURCE_REF_MAPPING",
                                            "error_type": "UNGROUNDED_SOURCE_REF_MAPPING",
                                            "severity": "warning",
                                            "slide_number": num,
                                            "message": f"Slide {num}: bullet {b_idx + 1} cites '{ref}' ('{line_text[:40]}...'), but shares no substantive concepts with it."
                                        })
            elif isinstance(b, (tuple, list)):
                bullet_texts.append(" ".join(str(x) for x in b))
            else:
                bullet_texts.append(str(b))

        bullet_tokens = extract_tokens(bullet_texts)
        bullet_tech_tokens = {
            t for t in bullet_tokens
            if any(c.isascii() and (c.isalpha() or c.isdigit()) for c in t) or '%' in t
        }
        raw_tech_tokens = {
            t for t in raw_tokens
            if any(c.isascii() and (c.isalpha() or c.isdigit()) for c in t) or '%' in t
        }

        # Collect allowed acronym expansions from raw tokens
        allowed_acronym_expansions = set()
        for rt in raw_tokens:
            rt_lower = rt.lower()
            if rt_lower in MEDICAL_ACRONYM_COMPONENTS:
                allowed_acronym_expansions.update(MEDICAL_ACRONYM_COMPONENTS[rt_lower])
            for acr, words in MEDICAL_ACRONYM_COMPONENTS.items():
                if rt_lower in words:
                    allowed_acronym_expansions.add(acr)
                    allowed_acronym_expansions.update(words)

        unsupported_tech = bullet_tech_tokens - raw_tech_tokens - allowed_acronym_expansions
        
        # Persian Clinical Pharmacology & Intervention Intrusion Audit
        raw_full_corpus = " ".join(raw_item.get("text_lines", []) + raw_item.get("ocr_text_lines", [])).lower()
        unsupported_persian_pharma = set()
        for bt in bullet_tokens:
            if bt in PERSIAN_PHARMA_INTERVENTIONS:
                en_drug = PERSIAN_PHARMA_INTERVENTIONS[bt].lower()
                synonyms = PHARMA_SYNONYMS.get(en_drug, {en_drug})
                if bt not in raw_full_corpus and not any(
                    syn in raw_full_corpus or syn in raw_tech_tokens
                    for syn in synonyms
                ):
                    unsupported_persian_pharma.add(bt)

        # Source Quote Verification
        all_raw_lines = raw_item.get("text_lines", []) + raw_item.get("ocr_text_lines", [])
        for b_idx, b in enumerate(trans_item.get("bullets", [])):
            if isinstance(b, dict) and "source_quote" in b:
                sq = str(b.get("source_quote", "")).strip()
                if sq:
                    sq_norm = normalize_for_matching(sq).lower()
                    if len(sq_norm) >= 6 and sq_norm not in raw_full_corpus and not any(sq_norm in normalize_for_matching(l).lower() for l in all_raw_lines):
                        issues.append({
                            "type": "UNVERIFIED_SOURCE_QUOTE",
                            "error_type": "UNVERIFIED_SOURCE_QUOTE",
                            "severity": "warning",
                            "slide_number": num,
                            "message": f"Slide {num}: bullet {b_idx + 1} source_quote '{sq[:40]}...' was not found in Raw Slide {num}."
                        })

        is_student_review = bool(trans_item.get("needs_student_review", False))
        all_unsupported = set()
        if is_substantive_raw and len(unsupported_tech) >= 4:
            all_unsupported.update(unsupported_tech)
        if unsupported_persian_pharma:
            all_unsupported.update(unsupported_persian_pharma)

        if all_unsupported and not is_student_review:
            err_msg = (
                f"UNSUPPORTED SLIDE BOX CONTENT at Slide {num}: Translated slide box introduces "
                f"ungrounded concepts {sorted(list(all_unsupported))[:6]} not found anywhere in Raw Slide {num}! "
                f"Track 2 (slide box) must strictly reflect slide content. "
                f"Supplementary reference notes belong in ref_note (Track 3) and spoken lecture belongs in spoken_lecture (Track 1)."
            )
            issues.append({
                "type": "UNSUPPORTED_SLIDE_BOX_CONTENT",
                "error_type": "UNSUPPORTED_SLIDE_BOX_CONTENT",
                "severity": "error",
                "slide_number": num,
                "unsupported_tokens": sorted(list(all_unsupported)),
                "message": err_msg,
                "remediation_action": f"Remove ungrounded external concepts {sorted(list(all_unsupported))[:4]} from Slide {num} bullets or move them to ref_note."
            })

        # Check 3.4b: Table Row Ungrounded Content Audit (Table Hallucination Gate)
        # Prevents parametric memory leakage into table_data (e.g. injecting Grade 0 into Wagner classification when raw slide only has 1-5)
        if td and not is_student_review:
            raw_full_table_text = " ".join(raw_item.get("text_lines", []) + raw_item.get("ocr_text_lines", [])).lower()
            raw_full_tokens = extract_tokens([raw_full_table_text])
            raw_norm = normalize_for_matching(raw_full_table_text)
            
            rows = []
            if isinstance(td, dict):
                rows = td.get("rows") or td.get("items", [])
            elif isinstance(td, (list, tuple)) and len(td) == 2:
                rows = td[1]
                
            for r_idx, r in enumerate(rows):
                row_str = ""
                if isinstance(r, dict):
                    row_str = r.get("text", "") + " " + " ".join(str(c) for c in r.get("cols", []))
                elif isinstance(r, (list, tuple)):
                    row_str = " ".join(str(c) for c in r)
                elif isinstance(r, str):
                    row_str = r
                
                # Check for numerical / grade classification hallucination (with Roman <-> Arabic equivalence):
                ROMAN_ARABIC_EQUIV = {
                    "1": {"1", "i"}, "2": {"2", "ii"}, "3": {"3", "iii"},
                    "4": {"4", "iv"}, "5": {"5", "v"}, "6": {"6", "vi"},
                    "i": {"1", "i"}, "ii": {"2", "ii"}, "iii": {"3", "iii"},
                    "iv": {"4", "iv"}, "v": {"5", "v"}, "vi": {"6", "vi"},
                    "0": {"0", "zero"},
                }
                for grade_match in re.finditer(r'(?:گرید|درجه|grade|stage|گروه|تیپ)\s*([0-9\u06F0-\u06F9IVXLCDM]+)', row_str, re.IGNORECASE):
                    found_grade = grade_match.group(1).lower()
                    grade_norm = normalize_for_matching(found_grade)
                    equivs = ROMAN_ARABIC_EQUIV.get(grade_norm, {grade_norm})
                    is_grounded_grade = any(
                        eq in raw_full_tokens
                        or re.search(rf'(?<![a-z0-9]){re.escape(eq)}(?![a-z0-9])', raw_norm)
                        or re.search(rf'(?<![a-z0-9]){re.escape(eq)}(?![a-z0-9])', raw_full_table_text)
                        for eq in equivs
                    )
                    if not is_grounded_grade:
                        issues.append({
                            "type": "UNGROUNDED_TABLE_ROW_CONTENT",
                            "error_type": "UNGROUNDED_TABLE_ROW_CONTENT",
                            "severity": "error",
                            "slide_number": num,
                            "row_index": r_idx,
                            "hallucinated_item": grade_match.group(0),
                            "message": (f"UNGROUNDED TABLE ROW CONTENT at Slide {num}, Row {r_idx + 1}: Table introduces fabricated category "
                                        f"'{grade_match.group(0)}' not found anywhere in Raw Slide {num}! Table data must strictly reflect "
                                        f"the slide content without parametric memory hallucination."),
                            "remediation_action": f"Remove ungrounded item '{grade_match.group(0)}' from Slide {num} table_data."
                        })

        # Check 3.4c: Per-Bullet Semantic Grounding, Audio Leakage & Bullet Count Inflation Audit
        # Enforces Track Isolation (Track 1 Spoken Lecture vs Track 2 Slide Box) and prevents
        # subagents from leaking spoken audio or fabricating extra bullets from parametric memory.
        trans_bullets = trans_item.get("bullets", [])
        if trans_bullets and not ceremonial and not is_pure_visual:
            raw_all_lines = [raw_title] + list(raw_lines) + list(ocr_lines)
            raw_all_text = " ".join(raw_all_lines)
            raw_substantive_tokens = extract_substantive_tokens(raw_all_lines)
            raw_expanded = expand_bilingual_concepts(raw_substantive_tokens)

            # Incorporate allowed acronym components and pharma synonyms into raw_expanded
            for rt in raw_substantive_tokens:
                rtl = rt.lower()
                if rtl in MEDICAL_ACRONYM_COMPONENTS:
                    raw_expanded.update(MEDICAL_ACRONYM_COMPONENTS[rtl])
                for acr, words in MEDICAL_ACRONYM_COMPONENTS.items():
                    if rtl in words:
                        raw_expanded.add(acr)
                        raw_expanded.update(words)
            for fa_drug, en_drug in PERSIAN_PHARMA_INTERVENTIONS.items():
                syns = PHARMA_SYNONYMS.get(en_drug.lower(), {en_drug.lower()})
                if any(s in raw_all_text.lower() for s in syns):
                    raw_expanded.add(fa_drug)

            raw_clean_digits_text = re.sub(r'(?<=\d)[,\u060C](?=\d{3}(?!\d))', '', raw_all_text.translate(COMBINED_DIGITS))
            raw_digits = set(re.findall(r'\d+', raw_clean_digits_text))
            _EN_WORD_DIGITS = {
                "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
                "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
                "first": "1", "second": "2", "third": "3",
            }
            raw_all_lower = raw_all_text.lower()
            for ew, ed in _EN_WORD_DIGITS.items():
                if re.search(rf'\b{ew}\b', raw_all_lower):
                    raw_digits.add(ed)

            spoken_txt = trans_item.get("spoken_lecture", "") or ""
            if isinstance(spoken_txt, list):
                spoken_txt = " ".join(str(s) for s in spoken_txt)
            spoken_norm = normalize_for_matching(spoken_txt).lower()
            spoken_tokens = extract_substantive_tokens([spoken_txt])

            num_raw_source_lines = len([l for l in raw_lines if l.strip()]) + len([l for l in ocr_lines if l.strip()])
            is_student_review = bool(trans_item.get("needs_student_review", False))
            sev = "warning" if (is_student_review and allow_review) else "error"

            ungrounded_bullets = []
            audio_leakage_bullets = []

            for b_idx, b in enumerate(trans_bullets):
                b_str = ""
                if isinstance(b, dict):
                    b_str = (b.get("lead", "") + " " + (b.get("text") or b.get("body") or "")).strip()
                elif isinstance(b, (tuple, list)):
                    b_str = " ".join(str(x) for x in b).strip()
                else:
                    b_str = str(b).strip()

                if not b_str or len(b_str.split()) < 2:
                    continue

                b_sub = extract_substantive_tokens([b_str])
                b_all = extract_tokens([b_str])
                b_clean_digits_text = re.sub(r'(?<=\d)[,\u060C](?=\d{3}(?!\d))', '', b_str.translate(COMBINED_DIGITS))
                b_digits = set(re.findall(r'\d+', b_clean_digits_text))

                # Check grounding against raw slide
                overlap_concept = evaluate_concept_overlap(raw_substantive_tokens, b_sub, b_str)
                overlap_expanded = b_sub.intersection(raw_expanded)
                overlap_direct = b_all.intersection(raw_substantive_tokens)
                b_expanded = expand_bilingual_concepts(b_sub)
                overlap_reverse = b_expanded.intersection(raw_substantive_tokens)

                # Check for fabricated numbers
                fabricated_digits = b_digits - raw_digits
                clinical_fabricated_digits = {d for d in fabricated_digits if d != str(b_idx + 1) and (not d.isdigit() or int(d) != (b_idx + 1))}

                is_grounded = bool(
                    (overlap_concept or overlap_expanded or overlap_direct or overlap_reverse or (b_digits and b_digits.intersection(raw_digits)) or (isinstance(b, dict) and b.get("source_refs")))
                    and not (clinical_fabricated_digits and len(trans_bullets) > max(1, num_raw_source_lines))
                )

                if not is_grounded:
                    # Check if ungrounded bullet leaked from spoken lecture
                    leakage_tokens = b_sub.intersection(spoken_tokens)
                    b_norm_snippet = normalize_for_matching(b_str)
                    is_substr_leak = len(b_norm_snippet) >= 15 and any(
                        b_norm_snippet[i:i+20] in spoken_norm
                        for i in range(0, max(1, len(b_norm_snippet) - 20), 10)
                    )

                    if len(leakage_tokens) >= 2 or is_substr_leak or (len(leakage_tokens) >= 1 and len(b_sub) <= 2):
                        audio_leakage_bullets.append((b_idx, b_str, leakage_tokens))
                        issues.append({
                            "type": "AUDIO_LEAKAGE_INTO_SLIDE_BOX",
                            "error_type": "AUDIO_LEAKAGE_INTO_SLIDE_BOX",
                            "severity": sev,
                            "slide_number": num,
                            "bullet_index": b_idx,
                            "bullet_text": b_str,
                            "common_spoken_terms": sorted(list(leakage_tokens)),
                            "message": (
                                f"AUDIO LEAKAGE INTO SLIDE BOX at Slide {num}, Bullet {b_idx + 1}: "
                                f"Translated bullet introduces concepts '{b_str[:60]}...' that were never on Raw Slide {num}, "
                                f"but were spoken in spoken_lecture ({sorted(list(leakage_tokens))[:4]})! "
                                f"Track 2 slide box bullets must strictly mirror raw presentation lines; "
                                f"spoken explanations belong exclusively in Track 1 (spoken_lecture)."
                            ),
                            "remediation_action": f"Remove ungrounded bullet {b_idx + 1} from Slide {num} bullets."
                        })
                    else:
                        ungrounded_bullets.append((b_idx, b_str))
                        issues.append({
                            "type": "PARAMETRIC_BULLET_FABRICATION",
                            "error_type": "PARAMETRIC_BULLET_FABRICATION",
                            "severity": sev,
                            "slide_number": num,
                            "bullet_index": b_idx,
                            "bullet_text": b_str,
                            "message": (
                                f"PARAMETRIC BULLET FABRICATION at Slide {num}, Bullet {b_idx + 1}: "
                                f"Translated bullet '{b_str[:60]}...' has zero grounding in Raw Slide {num} "
                                f"and was fabricated from external medical memory! Track 2 slide box bullets must strictly "
                                f"mirror the presentation slide without adding ungrounded diagnostic criteria, rules, or facts."
                            ),
                            "remediation_action": f"Remove fabricated bullet {b_idx + 1} from Slide {num} bullets."
                        })

            # Check for Bullet Count Inflation when ungrounded bullets are detected
            if (ungrounded_bullets or audio_leakage_bullets) and len(trans_bullets) > max(1, num_raw_source_lines):
                issues.append({
                    "type": "BULLET_COUNT_INFLATION",
                    "error_type": "BULLET_COUNT_INFLATION",
                    "severity": sev,
                    "slide_number": num,
                    "raw_line_count": num_raw_source_lines,
                    "bullet_count": len(trans_bullets),
                    "message": (
                        f"BULLET COUNT INFLATION at Slide {num}: Translated slide contains {len(trans_bullets)} bullets "
                        f"for {num_raw_source_lines} raw presentation lines, including ungrounded/leaked bullets! "
                        f"Track 2 slide box must maintain strict 1-to-1 fidelity with raw presentation lines."
                    ),
                    "remediation_action": f"Trim Slide {num} bullets to match the {num_raw_source_lines} raw presentation lines."
                })

    elif not ceremonial:
        # Check for silent bypass on text slides
        raw_text_len = sum(len(l.strip()) for l in raw_lines)
        is_visual_or_img = bool(raw_item.get("is_image_only", False) or raw_item.get("has_images", False) or trans_item.get("is_image_only", False))
        if raw_text_len >= 30 and not is_visual_or_img:
            warn_msg = f"UNVERIFIED SLIDE CONTENT at Slide {num}: Raw slide has {raw_text_len} characters of text, but 0 substantive tokens were extracted for alignment matching!"
            issues.append({
                "type": "UNVERIFIED_SLIDE_CONTENT",
                "error_type": "UNVERIFIED_SLIDE_CONTENT",
                "severity": "warning",
                "slide_number": num,
                "message": warn_msg
            })
            
    _check_structural_extras(num, raw_item, trans_item, issues)
    return issues

def main():
    parser = argparse.ArgumentParser(description="Mandatory Automated Alignment Verification Gate & Auto-Remediation")
    parser.add_argument("--raw", "-r", required=True, help="Path to raw_slides.json")
    parser.add_argument("--translated", "-t", required=True, help="Path to translated_slides.json")
    parser.add_argument("--diagnostic-json", "-j", default="alignment_diagnostic_slides.json", help="Path to write JSON diagnostic report")
    parser.add_argument("--auto-fix", action="store_true", help="Automatically repair missing slide gaps")
    parser.add_argument("--ref-corpus", help="Optional path to reference book corpus (file/folder) for ref_note grounding verification")
    parser.add_argument("--allow-review", action="store_true", help="Allow REVIEW_REQUIRED state for slides with needs_student_review: true")
    parser.add_argument("--img-dir", default=None, help="Optional slide images directory to audit visual assets (e.g. ./slide_images)")
    args = parser.parse_args()
    
    if not os.path.exists(args.raw):
        print(f"Error: Raw slides file '{args.raw}' does not exist!", file=sys.stderr)
        sys.exit(1)
    if not os.path.exists(args.translated):
        print(f"Error: Translated slides file '{args.translated}' does not exist!", file=sys.stderr)
        sys.exit(1)
        
    with open(args.raw, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
        raw_list = raw_data.get("slides", []) if isinstance(raw_data, dict) else raw_data
    with open(args.translated, "r", encoding="utf-8") as f:
        trans_data = json.load(f)
        trans_list = trans_data.get("slides", []) if isinstance(trans_data, dict) else trans_data
        
    errors = []
    warnings = []
    diagnostics = {
        "gate_status": "PENDING",
        "total_raw": 0,
        "total_translated": 0,
        "errors": [],
        "warnings": [],
        "remediation_hints": []
    }

    from collections import Counter

    # 1. Parse raw slide numbers and check for duplicates & invalid values
    raw_numbers = []
    raw_db = {}
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            err_msg = f"MALFORMED RAW SLIDE: Item at index {idx} in raw_slides.json is not a valid JSON dict!"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "SCHEMA_VALIDATION_ERROR",
                "message": err_msg,
                "remediation_action": "Ensure raw_slides.json contains a list of slide dicts.",
            })
            continue
        val = item.get("slide_number")
        try:
            num = int(val)
        except (ValueError, TypeError):
            err_msg = f"MALFORMED SLIDE NUMBER in raw_slides.json at index {idx}: expected integer, got {val!r}"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "SCHEMA_VALIDATION_ERROR",
                "message": err_msg,
                "remediation_action": "Ensure all slide_number values are positive integers."
            })
            continue
        raw_numbers.append(num)
        raw_db[num] = item

    raw_counts = Counter(raw_numbers)
    for num, count in raw_counts.items():
        if count > 1:
            err_msg = f"DUPLICATE SLIDE NUMBER in raw_slides.json: Slide index {num} appears {count} times!"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "DUPLICATE_SLIDE_NUMBER",
                "slide_number": num,
                "count": count,
                "message": err_msg,
                "remediation_action": f"Remove duplicate slide entries for slide {num}."
            })

    # 2. Parse translated slide numbers and check for duplicates & invalid values
    trans_numbers = []
    trans_db = {}
    for idx, item in enumerate(trans_list):
        if not isinstance(item, dict):
            err_msg = f"MALFORMED TRANSLATED SLIDE: Item at index {idx} in translated_slides.json is not a valid JSON dict!"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "SCHEMA_VALIDATION_ERROR",
                "message": err_msg,
                "remediation_action": "Ensure translated_slides.json contains a list of slide dicts.",
            })
            continue
        val = item.get("slide_number")
        try:
            num = int(val)
        except (ValueError, TypeError):
            err_msg = f"MALFORMED SLIDE NUMBER in translated_slides.json at index {idx}: expected integer, got {val!r}"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "SCHEMA_VALIDATION_ERROR",
                "message": err_msg,
                "remediation_action": "Ensure all slide_number values are positive integers."
            })
            continue
        trans_numbers.append(num)
        trans_db[num] = item

    trans_counts = Counter(trans_numbers)
    for num, count in trans_counts.items():
        if count > 1:
            err_msg = f"DUPLICATE SLIDE NUMBER in translated_slides.json: Slide index {num} appears {count} times!"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "DUPLICATE_SLIDE_NUMBER",
                "slide_number": num,
                "count": count,
                "message": err_msg,
                "remediation_action": f"Remove duplicate slide entries for slide {num}."
            })

    total_raw = len(raw_db)
    total_trans = len(trans_db)
    total_slides = max(total_raw, total_trans)
    diagnostics["total_raw"] = total_raw
    diagnostics["total_translated"] = total_trans

    if args.auto_fix:
        if auto_fix_gaps(raw_db, trans_db, args.translated, total_slides):
            total_trans = len(trans_db)
            total_slides = max(total_raw, total_trans)

    print("=" * 65)
    print("🔍 MANDATORY AUTOMATED ALIGNMENT VERIFICATION GATE")
    print("=" * 65)
    print(f"• Total Raw Slides: {total_raw}")
    print(f"• Total Translated Slides: {total_trans}")

    # Check 0: Structural Schema Validation for translated_slides.json
    available_nums = set(trans_db.keys())
    for idx, item in enumerate(trans_list):
        schema_errs = validate_slide_schema(item, idx + 1, available_slide_nums=available_nums)
        for serr in schema_errs:
            err_msg = f"SCHEMA VALIDATION ERROR: {serr}"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "SCHEMA_VALIDATION_ERROR",
                "slide_index": idx + 1,
                "message": err_msg,
                "remediation_action": "Fix field type or missing required key in translated_slides.json."
            })
            
    # Check 1: Slide Count Match
    if total_raw != total_trans:
        err_msg = f"COUNT MISMATCH: Raw presentation has {total_raw} slides, but translated database has {total_trans} slides!"
        errors.append(err_msg)
        diagnostics["errors"].append({
            "error_type": "COUNT_MISMATCH",
            "message": err_msg,
            "remediation_action": "Run with --auto-fix or ensure every presentation page from 1 to N is defined in translated_slides.json."
        })
        
    # Check 2: Strict Consecutive Indexing (1 to N, zero gap, zero drop)
    for num in range(1, total_slides + 1):
        if num not in raw_db:
            err_msg = f"MISSING RAW SLIDE: Slide index {num} is missing from raw_slides.json!"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "MISSING_RAW_SLIDE",
                "slide_number": num,
                "message": err_msg,
                "remediation_action": f"Check extraction script for slide {num}."
            })
        if num not in trans_db:
            err_msg = f"MISSING TRANSLATED SLIDE: Slide index {num} is missing from translated_slides.json (Page Index Invariance violated)!"
            errors.append(err_msg)
            diagnostics["errors"].append({
                "error_type": "INDEX_GAP",
                "slide_number": num,
                "message": err_msg,
                "remediation_action": f"Auto-remediation available: Insert Student Review slide at index {num} or rerun verify_slide_alignment.py with --auto-fix."
            })
            
    # Check 3: Anchor Word Alignment and Shift Detection
    img_dir_audit = args.img_dir or ("./slide_images" if os.path.isdir("./slide_images") else None)
    for num in range(1, min(total_raw, total_trans) + 1):
        raw_item = raw_db[num]
        trans_item = trans_db[num]
        slide_issues = check_slide_pair(raw_item, trans_item, trans_db, allow_review=getattr(args, "allow_review", False), img_dir=img_dir_audit)
        for issue in slide_issues:
            if issue.get("severity") == "error":
                errors.append(issue["message"])
                diagnostics["errors"].append(issue)
            else:
                warnings.append(issue["message"])
                diagnostics["warnings"].append(issue)

    # Check 4: Mandatory ref_note verification, Grounding/Hallucination Check & Anti-Proliferation
    ref_corpus_chunks = load_ref_corpus(args.ref_corpus) if args.ref_corpus else []
    if args.ref_corpus:
        print(f"• Reference Corpus Loaded: {len(ref_corpus_chunks)} text chunks for ref_note grounding check.")

    total_lectured_slides = 0
    lectured_slides_with_ref_note = []

    for num in range(1, min(total_raw, total_trans) + 1):
        trans_item = trans_db[num]
        raw_item = raw_db.get(num, {})
        if is_ceremonial_slide(trans_item) or is_ceremonial_slide(raw_item):
            # Exempt ceremonial / non-academic slides from ref_note checks
            continue
            
        ref_note = trans_item.get("ref_note", "").strip()
        is_skipped = bool(trans_item.get("is_skipped") or trans_item.get("unvoiced") or trans_item.get("skipped_by_professor"))
        needs_exp = bool(trans_item.get("needs_reference_expansion"))
        spoken_words = len(trans_item.get("spoken_lecture", "").split())

        if not is_skipped and spoken_words >= REF_NOTE_SUPPRESSION_WORD_THRESHOLD:
            total_lectured_slides += 1
            if ref_note and not needs_exp:
                lectured_slides_with_ref_note.append(num)

        if is_skipped:
            ref_words = len(ref_note.split())
            if not ref_note:
                err_msg = f"MISSING REF NOTE: Slide {num} is marked as skipped/unvoiced by professor, but lacks mandatory 'ref_note' supplementary commentary!"
                errors.append(err_msg)
                diagnostics["errors"].append({
                    "error_type": "MISSING_REF_NOTE",
                    "slide_number": num,
                    "message": err_msg,
                    "remediation_action": f"Provide substantive 15-30 word clinical explanation in 'ref_note' for unvoiced Slide {num}."
                })
            elif ref_words < 12:
                err_msg = f"SUPERFICIAL REF NOTE: Slide {num} 'ref_note' contains only {ref_words} words (minimum 12 words required for clinical comprehension)."
                errors.append(err_msg)
                diagnostics["errors"].append({
                    "error_type": "SUPERFICIAL_REF_NOTE",
                    "slide_number": num,
                    "word_count": ref_words,
                    "message": err_msg,
                    "remediation_action": f"Expand 'ref_note' for Slide {num} with high-yield clinical context from curriculum textbook."
                })

        if ref_note:
            if has_ref_note_prefix(ref_note):
                warn_msg = (
                    f"DUPLICATE REF TITLE ADVISORY at Slide {num}: 'ref_note' contains a redundant "
                    f"lead title or emoji prefix (e.g., '💡 شرح تکمیلی...'). Word compiler will "
                    f"automatically sanitize this to prevent dual prepending in DOCX."
                )
                warnings.append(warn_msg)
                diagnostics["warnings"].append({
                    "warning_type": "DUPLICATE_REF_TITLE_PREFIX",
                    "slide_number": num,
                    "message": warn_msg,
                    "remediation_action": "Omit lead title and emoji from 'ref_note' in JSON; Word compiler prepends royal purple header automatically."
                })

            ref_tokens = extract_tokens([ref_note])
            substantive_ref_tokens = {t for t in ref_tokens if len(t) >= 3 or (len(t) >= 2 and any(c.isupper() for c in t))}
            
            if ref_corpus_chunks:
                # Mode A: Grounding check against provided reference corpus
                max_overlap = 0.0
                for chunk in ref_corpus_chunks:
                    c_overlap = len(substantive_ref_tokens.intersection(chunk["tokens"])) / max(len(substantive_ref_tokens), 1)
                    if c_overlap > max_overlap:
                        max_overlap = c_overlap
                if max_overlap < 0.25:
                    warn_msg = f"REF NOTE GROUNDING ADVISORY at Slide {num}: 'ref_note' has low overlap ({max_overlap*100:.1f}%) with provided reference corpus. Verify source citation."
                    warnings.append(warn_msg)
                    diagnostics["warnings"].append({
                        "warning_type": "REF_NOTE_UNGROUNDED",
                        "slide_number": num,
                        "overlap": max_overlap,
                        "message": warn_msg
                    })
            else:
                # Mode B: Semantic topic coherence & medical terminology density check
                if len(substantive_ref_tokens) < 2:
                    warn_msg = f"REF NOTE DENSITY WARNING at Slide {num}: 'ref_note' contains fewer than 2 substantive clinical/scientific terms ({list(substantive_ref_tokens)}). Avoid generic filler prose."
                    warnings.append(warn_msg)
                    diagnostics["warnings"].append({
                        "warning_type": "REF_NOTE_LOW_DENSITY",
                        "slide_number": num,
                        "substantive_tokens": list(substantive_ref_tokens),
                        "message": warn_msg
                    })
                slide_topic_text = (trans_item.get("title_en", "") + " " + trans_item.get("title_fa", "") + " " +
                                    raw_item.get("title", "") + " " + " ".join(raw_item.get("text_lines", [])))
                slide_topic_tokens = extract_tokens([slide_topic_text])
                coherence_overlap = substantive_ref_tokens.intersection(slide_topic_tokens)
                if not coherence_overlap and len(slide_topic_tokens) >= 3:
                    warn_msg = f"REF NOTE TOPIC COHERENCE ADVISORY at Slide {num}: 'ref_note' does not share direct terminology with Slide {num}'s title or bullets. Ensure it directly clarifies this slide's mechanism."
                    warnings.append(warn_msg)
                    diagnostics["warnings"].append({
                        "warning_type": "REF_NOTE_LOW_COHERENCE",
                        "slide_number": num,
                        "message": warn_msg
                    })

    if total_lectured_slides >= 4:
        ratio = len(lectured_slides_with_ref_note) / total_lectured_slides
        if ratio > 0.25:
            warn_msg = (
                f"EXCESSIVE REF NOTE PROLIFERATION: {len(lectured_slides_with_ref_note)} of {total_lectured_slides} "
                f"({ratio*100:.1f}%) lectured slides have supplementary 'ref_note'. "
                f"'ref_note' is strictly reserved for skipped/unvoiced slides (<30-40 spoken words) or essential unvoiced pathways. "
                f"Affected slides: {lectured_slides_with_ref_note}"
            )
            warnings.append(warn_msg)
            diagnostics["warnings"].append({
                "warning_type": "EXCESSIVE_REF_NOTE_PROLIFERATION",
                "total_lectured": total_lectured_slides,
                "ref_note_count": len(lectured_slides_with_ref_note),
                "ratio": ratio,
                "slides": lectured_slides_with_ref_note,
                "message": warn_msg,
                "remediation_action": "Omit 'ref_note' (set to \"\") on slides where professor already delivered a full lecture."
            })

    # Check 5: Multi-Agent Parallel Orchestration Compliance Guard
    if total_slides > 12:
        manifest_file = "batches/batches_manifest.json"
        merge_file = "batches/merge_report.json"
        if not os.path.exists(manifest_file) and not os.path.exists(merge_file):
            mono_warn = (
                f"MONOLITHIC_EXECUTION_DETECTED: Presentation has {total_slides} slides (> 12 threshold), "
                "but no parallel subagent batch manifest ('batches/batches_manifest.json') or merge report was found! "
                "Writing 12+ slides in a single session causes attention rot and table omissions. "
                "Enforce Three-Tier Multi-Agent Parallel Orchestration via 'run_pipeline.py partition' & invoke_subagent."
            )
            warnings.append(mono_warn)
            diagnostics["warnings"].append({
                "warning_type": "MONOLITHIC_EXECUTION_DETECTED",
                "total_slides": total_slides,
                "message": mono_warn,
                "remediation_action": "Run 'run_pipeline.py partition --batch-size 12' and launch parallel Slide-Batch Worker subagents via invoke_subagent."
            })

    # Check 5.1: Initial TOC Section Check
    if any(s.get("section_title") for s in trans_list) and not trans_list[0].get("section_title"):
        warn_msg = (
            "TOC_INITIAL_SECTION_MISSING: Slide 1 lacks 'section_title' while later slides have section titles. "
            "Word pamphlet compiler will automatically synthesize an introductory section title to prevent omitting opening slides from TOC."
        )
        warnings.append(warn_msg)
        diagnostics["warnings"].append({
            "warning_type": "TOC_INITIAL_SECTION_MISSING",
            "message": warn_msg,
            "remediation_action": "Provide 'section_title' for Slide 1 or allow auto-synthesis by Word compiler."
        })

    # Check 5.2: Timestamp Monotonicity and Chunk-Relative Reset Audit
    from text_utils import extract_timestamps, format_seconds_to_time
    max_prev_sec = 0
    for num in range(1, total_slides + 1):
        t_item = trans_db.get(num, {})
        t_str = t_item.get("audio_time_range") or t_item.get("audio_time")
        if t_str:
            times = extract_timestamps(str(t_str))
            if times:
                st_sec = times[0]
                has_xref = bool(t_item.get("cross_references"))
                if num >= 5 and st_sec < 180 and max_prev_sec >= 480 and not has_xref:
                    warn_msg = (
                        f"CHUNK_RELATIVE_TIMESTAMP_RESET at Slide {num}: Timestamp ('{t_str}') resets to near 00:00 "
                        f"while preceding slides reached {format_seconds_to_time(max_prev_sec)}. "
                        "Subagents must calculate global continuous lecture timestamps instead of chunk-relative times."
                    )
                    warnings.append(warn_msg)
                    diagnostics["warnings"].append({
                        "warning_type": "CHUNK_RELATIVE_TIMESTAMP_RESET",
                        "error_type": "CHUNK_RELATIVE_TIMESTAMP_RESET",
                        "slide_number": num,
                        "timestamp": str(t_str),
                        "max_preceding_time": format_seconds_to_time(max_prev_sec),
                        "message": warn_msg,
                        "remediation_action": f"Convert Slide {num} timestamp to global lecture time by adding the chunk start offset."
                    })
                max_prev_sec = max(max_prev_sec, st_sec)

    # Check 5.3: Lecture Termination & Hallucinated Trailing Lecture Displacement Audit
    sorted_trans_slides = [trans_db[num] for num in range(1, total_slides + 1) if num in trans_db]
    termination_slide = detect_lecture_termination_slide(sorted_trans_slides)

    if termination_slide is not None:
        earlier_lectures = {}
        for num in range(1, termination_slide):
            t_item = trans_db.get(num, {})
            spk = (t_item.get("spoken_lecture") or "").strip()
            if len(spk) >= 30:
                earlier_lectures[num] = spk

        for num in range(termination_slide + 1, total_slides + 1):
            t_item = trans_db.get(num, {})
            spk = (t_item.get("spoken_lecture") or "").strip()
            if spk:
                for prev_n, prev_spk in earlier_lectures.items():
                    if spk == prev_spk or (len(spk) > 40 and spk in prev_spk) or (len(prev_spk) > 40 and prev_spk in spk):
                        err_msg = (
                            f"HALLUCINATED_TRAILING_LECTURE_DISPLACEMENT at Slide {num}: Lecture terminated at Slide {termination_slide}, "
                            f"but Slide {num} hallucinates/repeats spoken lecture from Slide {prev_n}! "
                            "Trailing slides after lecture completion must have 'is_skipped': true, 'spoken_lecture': \"\", and mandatory 'ref_note'."
                        )
                        warnings.append(err_msg)
                        diagnostics["warnings"].append({
                            "warning_type": "HALLUCINATED_TRAILING_LECTURE_DISPLACEMENT",
                            "error_type": "HALLUCINATED_TRAILING_LECTURE_DISPLACEMENT",
                            "severity": "warning",
                            "slide_number": num,
                            "source_slide": prev_n,
                            "message": err_msg,
                            "remediation_action": f"Set 'is_skipped': true, 'spoken_lecture': \"\", and provide 'ref_note' for unvoiced Slide {num}."
                        })
                        break

    print("-" * 65)
    if warnings:
        print(f"⚠️  {len(warnings)} Advisory Warnings:")
        for w in warnings[:5]:
            print(f"   - {w}")
        if len(warnings) > 5:
            print(f"   ... and {len(warnings) - 5} more warnings.")
            
    if errors:
        diagnostics["gate_status"] = "FAILED"
        print(f"\n❌ GATE FAILED: {len(errors)} Critical Alignment Errors detected!")
        for e in errors:
            print(f"   [FAIL] {e}")
            
        print("\n💡 ACTIONABLE REMEDIATION HINTS:")
        for diag in diagnostics["errors"]:
            remed = diag.get("remediation_action", diag.get("message", "Review slide alignment."))
            print(f"   • [{diag['error_type']}] Slide {diag.get('slide_number', 'N/A')}: {remed}")
            diagnostics["remediation_hints"].append(remed)
            
        # Write JSON diagnostic
        try:
            with open(args.diagnostic_json, "w", encoding="utf-8") as f:
                json.dump(diagnostics, f, ensure_ascii=False, indent=2)
            print(f"\n📁 Structured diagnostic written to: '{args.diagnostic_json}'")
        except Exception as ex:
            print(f"Could not write diagnostic JSON: {ex}", file=sys.stderr)
            
        print("\nDocument generation ABORTED. Fix translated_slides.json using the hints above before proceeding.")
        sys.exit(1)
        
    diagnostics["gate_status"] = "PASSED"
    try:
        with open(args.diagnostic_json, "w", encoding="utf-8") as f:
            json.dump(diagnostics, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
        
    print("\n✅ GATE PASSED: 100% Page Index Invariance and Content Alignment Verified!")
    print(f"All {total_slides} slides are strictly consecutive with zero offset drift.")
    print("=" * 65)
    sys.exit(0)

if __name__ == "__main__":
    main()
