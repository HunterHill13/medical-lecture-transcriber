#!/usr/bin/env python3
"""
batch_orchestrator.py: Deterministic Multi-Agent Map-Reduce Partitioner, Boundary-Safe Merger,
and QA Critic Audit Engine for the Medical Lecture Transcriber Pipeline (v5.8.0).

Provides three deterministic engineering safeguards for multi-agent parallel execution:
1. `partition_slides`: Slices `raw_slides.json` into disjoint slide batches (default 10-12 slides)
   inside `batches/` with a 1-slide read-only Context Halo (`halo_prev`, `halo_next`) and explicit
   per-slide vision/table checklists so parallel subagents never suffer from boundary drift or
   file write contention.
2. `merge_slide_batches`: Collects isolated `batches/translated_batch_XX_YY.json` shard files,
   strips any accidental halo slides, normalizes LaTeX math and `ref_note` prefixes, resolves
   transitive/cross-batch `parent_lecture_slide` chains, deduplicates boundary lecture repeats,
   verifies 1-to-N index invariance, and writes the canonical `translated_slides.json`.
3. `run_qa_preflight_and_validate`: Generates a targeted inspection dossier for the independent
   QA Critic Subagent (listing all table slides, visual slides, batch boundaries, and numerical
   slides) and validates `qa_audit_report.json`.
"""

import os
import sys
import re
import glob
import json
import math
import argparse
from typing import Dict, List, Any, Tuple, Optional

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
    clean_lecture_parentheses,
    clean_pamphlet_voice,
    sanitize_latex_math,
    sanitize_ref_note,
    normalize_for_display,
    prune_redundant_slide_reading,
    detect_lecture_termination_slide,
    REF_NOTE_SUPPRESSION_WORD_THRESHOLD,
    extract_tokens,
    extract_substantive_tokens,
    evaluate_concept_overlap,
    parse_time_to_seconds,
    format_seconds_to_time,
    extract_clinical_facts,
)


def _to_posix(path: str) -> str:
    return path.replace("\\", "/") if path else ""


def _load_json_slides(path: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Loads a JSON file that is either a list of slide dicts or a dict with a 'slides' key."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        slides = data.get("slides", [])
        meta = {k: v for k, v in data.items() if k != "slides"}
        return slides, meta
    elif isinstance(data, list):
        return data, {}
    else:
        raise ValueError(f"Invalid JSON structure in {path}: expected list or dict with 'slides'.")


def _slide_needs_vision(raw_slide: Dict[str, Any]) -> bool:
    # Native PPTX/PDF tables with extracted raw_tables do NOT need expensive vision tokens!
    has_native_extracted_table = bool(
        raw_slide.get("raw_tables")
        and not raw_slide.get("has_image_table")
        and not raw_slide.get("is_scanned")
    )
    if raw_slide.get("has_image_table") or raw_slide.get("is_image_only") or raw_slide.get("is_pure_visual"):
        return True
    if raw_slide.get("ocr_uncertain") or raw_slide.get("is_scanned"):
        return True
    if raw_slide.get("has_charts") or raw_slide.get("has_smartart") or raw_slide.get("has_standalone_figure"):
        return True
    if raw_slide.get("has_tables") and not has_native_extracted_table:
        return True
    if raw_slide.get("needs_vision_inspection") and not has_native_extracted_table:
        return True
    return False


def _resolve_slide_image_path(raw_slide: Dict[str, Any], s_num: int) -> str:
    return _to_posix(
        raw_slide.get("composite_fig_path")
        or raw_slide.get("fig_path")
        or raw_slide.get("img_path")
        or raw_slide.get("image_path")
        or f"slide_images/slide_{s_num:02d}.png"
    )


def _slide_has_table(raw_slide: Dict[str, Any]) -> bool:
    return bool(
        raw_slide.get("has_tables")
        or raw_slide.get("has_image_table")
        or raw_slide.get("has_table")
        or (isinstance(raw_slide.get("tables"), list) and len(raw_slide["tables"]) > 0)
    )


def _sanitize_table_rows(rows: List[Any]) -> List[Any]:
    new_rows = []
    for r in rows:
        if isinstance(r, dict):
            nr = dict(r)
            if isinstance(nr.get("text"), str):
                nr["text"] = sanitize_latex_math(nr["text"])
            if isinstance(nr.get("cols"), list):
                nr["cols"] = [sanitize_latex_math(str(c)) for c in nr["cols"]]
            new_rows.append(nr)
        elif isinstance(r, list):
            new_rows.append([sanitize_latex_math(str(c)) for c in r])
        elif isinstance(r, str):
            new_rows.append(sanitize_latex_math(r))
        else:
            new_rows.append(r)
    return new_rows


def _sanitize_slide_object(slide: Dict[str, Any], ref_book_name: str = "رفرنس") -> Dict[str, Any]:
    """Applies deterministic LaTeX math, table canonicalization, and ref_note sanitization across all fields of a slide dict."""
    s = dict(slide)
    s.pop("_halo_role", None)

    # Fill sparse shard output defaults so subagents can omit empty optional fields
    s.setdefault("spoken_lecture", "")
    s.setdefault("ref_note", "")
    s.setdefault("qa_list", [])
    s.setdefault("cross_references", [])
    s.setdefault("is_ceremonial", False)
    s.setdefault("is_skipped", False)

    # Normalize cluster_parent alias -> parent_lecture_slide
    if "cluster_parent" in s:
        cp_val = s.pop("cluster_parent")
        if s.get("parent_lecture_slide") is None and cp_val is not None:
            s["parent_lecture_slide"] = cp_val

    for str_key in ("title_fa", "title_en", "section_title", "spoken_lecture", "audio_time_range"):
        if isinstance(s.get(str_key), str):
            s[str_key] = sanitize_latex_math(s[str_key])
    if isinstance(s.get("spoken_lecture"), str):
        s["spoken_lecture"] = clean_pamphlet_voice(clean_lecture_parentheses(s["spoken_lecture"]))

    if isinstance(s.get("ref_note"), str) and s["ref_note"].strip():
        s["ref_note"] = sanitize_ref_note(sanitize_latex_math(s["ref_note"]))
        
        # Anti-proliferation check: suppress ref_note if professor gave full lecture (>= 60 words)
        # unless explicitly flagged for reference expansion or skipped/unvoiced.
        spoken_txt = s.get("spoken_lecture", "") or ""
        spoken_wcnt = len(spoken_txt.split())
        is_skip = bool(s.get("is_skipped") or s.get("unvoiced") or s.get("skipped_by_professor"))
        needs_exp = bool(s.get("needs_reference_expansion"))
        if spoken_wcnt >= REF_NOTE_SUPPRESSION_WORD_THRESHOLD and not is_skip and not needs_exp:
            s["ref_note"] = ""

    if isinstance(s.get("bullets"), list):
        clean_bullets = []
        for b in s["bullets"]:
            if isinstance(b, dict):
                cb = dict(b)
                if isinstance(cb.get("lead"), str):
                    cb["lead"] = sanitize_latex_math(cb["lead"])
                if not cb.get("text") and isinstance(cb.get("body"), str):
                    cb["text"] = cb["body"]
                if isinstance(cb.get("text"), str):
                    cb["text"] = sanitize_latex_math(cb["text"])
                clean_bullets.append(cb)
            elif isinstance(b, list):
                clean_bullets.append([sanitize_latex_math(str(x)) for x in b])
            elif isinstance(b, str):
                clean_bullets.append(sanitize_latex_math(b))
            else:
                clean_bullets.append(b)
        s["bullets"] = clean_bullets

    # Sanitize and canonicalize table_data / structured_tables / reference_tables
    for tbl_key in ("table_data", "structured_tables", "reference_tables"):
        tbl_val = s.get(tbl_key)
        if isinstance(tbl_val, dict):
            ct = dict(tbl_val)
            if isinstance(ct.get("headers"), list):
                ct["headers"] = [sanitize_latex_math(str(h)) for h in ct["headers"]]
            raw_rows = ct.get("rows") if isinstance(ct.get("rows"), list) else ct.get("items")
            if isinstance(raw_rows, list):
                ct["rows"] = _sanitize_table_rows(raw_rows)
                if "items" in ct:
                    ct.pop("items", None)
            s[tbl_key] = ct
        elif isinstance(tbl_val, list):
            # Could be [headers, rows] or list of table dicts
            if len(tbl_val) == 2 and isinstance(tbl_val[0], list) and isinstance(tbl_val[1], list) and (
                not tbl_val[0] or isinstance(tbl_val[0][0], str)
            ):
                headers = [sanitize_latex_math(str(h)) for h in tbl_val[0]]
                rows = _sanitize_table_rows(tbl_val[1])
                s[tbl_key] = [headers, rows]
            else:
                new_list = []
                for item in tbl_val:
                    if isinstance(item, dict):
                        ct = dict(item)
                        if isinstance(ct.get("headers"), list):
                            ct["headers"] = [sanitize_latex_math(str(h)) for h in ct["headers"]]
                        raw_rows = ct.get("rows") if isinstance(ct.get("rows"), list) else ct.get("items")
                        if isinstance(raw_rows, list):
                            ct["rows"] = _sanitize_table_rows(raw_rows)
                            if "items" in ct:
                                ct.pop("items", None)
                        new_list.append(ct)
                    else:
                        new_list.append(item)
                s[tbl_key] = new_list[0] if len(new_list) == 1 and isinstance(new_list[0], dict) else new_list

    # Canonicalize structured_tables / reference_tables into table_data if table_data is absent
    if not s.get("table_data"):
        for alias_key in ("structured_tables", "reference_tables"):
            alias_val = s.get(alias_key)
            if alias_val:
                if isinstance(alias_val, list) and len(alias_val) >= 1 and isinstance(alias_val[0], dict):
                    s["table_data"] = alias_val[0]
                else:
                    s["table_data"] = alias_val
                break

    return s


def _slide_has_valid_translated_table(slide: Dict[str, Any]) -> bool:
    """Checks whether a translated slide has a non-empty structured table."""
    for key in ("table_data", "structured_tables", "reference_tables"):
        val = slide.get(key)
        if not val:
            continue
        if isinstance(val, dict):
            headers = val.get("headers", [])
            rows = val.get("rows") or val.get("items", [])
            if headers and rows:
                return True
        elif isinstance(val, list):
            if len(val) == 2 and isinstance(val[0], list) and isinstance(val[1], list) and val[0] and val[1]:
                return True
            for item in val:
                if isinstance(item, dict) and item.get("headers") and (item.get("rows") or item.get("items")):
                    return True
    return False


def route_transcripts_to_batches(
    batches_slides: List[List[Dict[str, Any]]],
    transcripts_dir: str = "transcripts",
    chunks_manifest_path: str = "chunks_manifest.json",
) -> List[List[Dict[str, Any]]]:
    """
    Deterministically routes relevant transcript chunks (+1-chunk safety halo on each side)
    to each slide batch using bilingual concept overlap and monotonic lecture progression.
    """
    num_batches = len(batches_slides)
    if num_batches == 0:
        return []
    if not transcripts_dir or not os.path.isdir(transcripts_dir):
        return [[] for _ in range(num_batches)]

    part_files = sorted(
        f for f in os.listdir(transcripts_dir)
        if re.match(r'^part\d+\.txt$', f, re.IGNORECASE)
    )
    if not part_files:
        return [[] for _ in range(num_batches)]

    manifest_chunks: Dict[int, Dict[str, Any]] = {}
    if chunks_manifest_path and os.path.exists(chunks_manifest_path):
        try:
            with open(chunks_manifest_path, "r", encoding="utf-8") as mf:
                m_data = json.load(mf)
            c_list = m_data.get("chunks", []) if isinstance(m_data, dict) else m_data
            if isinstance(c_list, list):
                for idx_c, c_item in enumerate(c_list, 1):
                    c_idx = int(c_item.get("index", idx_c))
                    manifest_chunks[c_idx] = c_item
        except Exception:
            pass

    chunk_infos = []
    for pos_idx, fname in enumerate(part_files, 1):
        m_num = re.search(r'(\d+)', fname)
        c_idx = int(m_num.group(1)) if m_num else pos_idx
        fpath = os.path.join(transcripts_dir, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as tf:
                txt = tf.read()
        except Exception:
            txt = ""

        start_sec = 0
        end_sec = 0
        m_chunk = manifest_chunks.get(c_idx, {})
        if "start_sec" in m_chunk:
            start_sec = int(m_chunk["start_sec"])
        elif m_chunk.get("timestamp_start"):
            start_sec = parse_time_to_seconds(str(m_chunk["timestamp_start"])) or 0
        if "end_sec" in m_chunk:
            end_sec = int(m_chunk["end_sec"])

        # Fallback: parse header '[HH:MM:SS - HH:MM:SS]' from transcript file
        hdr_m = re.search(r'\[\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*-\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*\]', txt[:200])
        if hdr_m:
            if start_sec == 0:
                start_sec = parse_time_to_seconds(hdr_m.group(1)) or 0
            if end_sec == 0:
                end_sec = parse_time_to_seconds(hdr_m.group(2)) or start_sec

        chunk_infos.append({
            "file": _to_posix(fpath),
            "chunk_index": c_idx,
            "global_start_sec": start_sec,
            "global_start_time": format_seconds_to_time(start_sec),
            "global_end_time": format_seconds_to_time(end_sec) if end_sec > 0 else "",
            "text": txt,
            "tokens": extract_tokens(txt),
        })

    C = len(chunk_infos)
    # Score each (batch, chunk) pair via bilingual concept overlap
    scores: List[List[int]] = []
    for target_slice in batches_slides:
        b_parts = []
        for s in target_slice:
            b_parts.append(str(s.get("title_raw", "") or ""))
            b_parts.extend(str(l) for l in (s.get("text_lines") or []))
            b_parts.extend(str(l) for l in (s.get("ocr_text_lines") or []))
        b_text = " ".join(b_parts)
        b_tokens = extract_substantive_tokens(b_text)
        row_scores = []
        for ci in chunk_infos:
            ov = evaluate_concept_overlap(b_tokens, ci["tokens"], ci["text"])
            direct = b_tokens.intersection(ci["tokens"])
            row_scores.append(len(ov) + len(direct))
        scores.append(row_scores)

    # Monotonic windowing + 1-chunk safety halo
    assigned_per_batch: List[List[Dict[str, Any]]] = []
    prev_c_start = 0
    for b_idx in range(num_batches):
        row = scores[b_idx]
        anchor = round((b_idx / max(1, num_batches - 1)) * (C - 1)) if num_batches > 1 else 0
        search_lo = min(prev_c_start, anchor)
        best_score = max(row[search_lo:]) if search_lo < C else 0
        if best_score > 0:
            # All chunks from search_lo onward achieving >= 50% of best_score (contiguous-ish window)
            thresh = max(1, int(best_score * 0.5))
            hits = [c for c in range(search_lo, C) if row[c] >= thresh]
            # Limit spread if distant noise matched, anchor around max-score chunk
            max_c = max(range(search_lo, C), key=lambda c: row[c])
            c_start = min(hits) if hits else max_c
            c_end = max(hits) if hits else max_c
            # Keep primary window tight around max_c
            if c_end - c_start > max(2, math.ceil(C / max(1, num_batches)) + 1):
                c_start = max_c
                c_end = max_c
            prev_c_start = c_start
        else:
            c_start = anchor
            c_end = anchor

        lo_halo = max(0, c_start - 1)
        hi_halo = min(C - 1, c_end + 1)
        entries = []
        for c in range(lo_halo, hi_halo + 1):
            ci = chunk_infos[c]
            role = "primary" if (c_start <= c <= c_end) else ("halo_prev" if c < c_start else "halo_next")
            entries.append({
                "file": ci["file"],
                "chunk_index": ci["chunk_index"],
                "global_start_sec": ci["global_start_sec"],
                "global_start_time": ci["global_start_time"],
                "global_end_time": ci["global_end_time"],
                "role": role,
            })
        assigned_per_batch.append(entries)

    return assigned_per_batch


def partition_slides(
    raw_slides_path: str = "raw_slides.json",
    batches_dir: str = "batches",
    batch_size: int = 12,
    halo_size: int = 1,
    img_dir: str = "slide_images",
    chunks_manifest_path: str = "chunks_manifest.json",
    transcripts_dir: str = "transcripts",
) -> Dict[str, Any]:
    """
    Slices `raw_slides.json` into disjoint slide batches of size `batch_size` (default 12),
    attaching a `halo_size` (default 1) read-only context halo before and after each batch.
    Also partitions audio chunks into parallel transcription groups if `chunks_manifest.json` exists.
    """
    if not os.path.exists(raw_slides_path):
        raise FileNotFoundError(f"Raw slides file not found: {raw_slides_path}")

    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")

    raw_slides, raw_meta = _load_json_slides(raw_slides_path)
    raw_slides_sorted = sorted(raw_slides, key=lambda x: int(x.get("slide_number", 0)))
    total_slides = len(raw_slides_sorted)

    os.makedirs(batches_dir, exist_ok=True)

    batch_entries = []
    num_batches = math.ceil(total_slides / batch_size) if total_slides > 0 else 0
    use_balanced = (batch_size >= 10 and total_slides > batch_size)
    if use_balanced:
        if (
            total_slides % batch_size in (1, 2, 3)
            and num_batches >= 2
            and math.ceil(total_slides / (num_batches - 1)) <= batch_size + 2
        ):
            num_batches -= 1

    batch_slices = []
    if use_balanced and num_batches > 0:
        base_sz, rem_sz = divmod(total_slides, num_batches)
        cur_idx = 0
        for b_idx in range(num_batches):
            sz = base_sz + (1 if b_idx < rem_sz else 0)
            batch_slices.append((cur_idx, cur_idx + sz, raw_slides_sorted[cur_idx:cur_idx + sz]))
            cur_idx += sz
    else:
        for b_idx in range(num_batches):
            start_idx = b_idx * batch_size
            end_idx = min(start_idx + batch_size, total_slides)
            batch_slices.append((start_idx, end_idx, raw_slides_sorted[start_idx:end_idx]))

    routed_transcripts = route_transcripts_to_batches(
        [slc for _, _, slc in batch_slices],
        transcripts_dir=transcripts_dir,
        chunks_manifest_path=chunks_manifest_path,
    )

    _SLIM_DROP_KEYS = {
        "ocr_hint", "render_diagnostic", "is_image_heavy", "is_image_text_bearing",
        "full_slide_rendered", "image_extraction_error", "student_review_note",
    }

    def _slim_raw_slide(sl: Dict[str, Any]) -> Dict[str, Any]:
        out = {}
        for k, v in sl.items():
            if k in _SLIM_DROP_KEYS:
                continue
            if k not in ("slide_number", "title_raw", "text_lines") and (v is False or v is None or v == "" or v == []):
                continue
            out[k] = v
        return out

    def _slim_halo_slide(hs: Dict[str, Any], role: str) -> Dict[str, Any]:
        return {
            "slide_number": hs.get("slide_number"),
            "title_raw": hs.get("title_raw", ""),
            "text_lines": (hs.get("text_lines") or [])[:3],
            "_halo_role": role,
        }

    for b_idx, (start_idx, end_idx, target_slice) in enumerate(batch_slices):
        assigned_transcripts = routed_transcripts[b_idx] if b_idx < len(routed_transcripts) else []

        start_num = int(target_slice[0]["slide_number"])
        end_num = int(target_slice[-1]["slide_number"])
        batch_id = f"batch_{start_num:02d}_{end_num:02d}"

        # Read-only context halo (slimmed)
        halo_prev = []
        if halo_size > 0 and start_idx > 0:
            for hs in raw_slides_sorted[max(0, start_idx - halo_size):start_idx]:
                halo_prev.append(_slim_halo_slide(hs, "read_only_prev_context"))

        halo_next = []
        if halo_size > 0 and end_idx < total_slides:
            for hs in raw_slides_sorted[end_idx:min(total_slides, end_idx + halo_size)]:
                halo_next.append(_slim_halo_slide(hs, "read_only_next_context"))

        slim_target_slice = [_slim_raw_slide(s) for s in target_slice]

        expected_nums = [int(s["slide_number"]) for s in target_slice]
        vision_slides = [int(s["slide_number"]) for s in target_slice if _slide_needs_vision(s)]
        table_slides = [int(s["slide_number"]) for s in target_slice if _slide_has_table(s)]

        raw_batch_filename = f"{batch_id}_raw.json"
        raw_batch_path = _to_posix(os.path.join(batches_dir, raw_batch_filename))
        output_shard_filename = f"translated_{batch_id}.json"
        output_shard_path = _to_posix(os.path.join(batches_dir, output_shard_filename))

        batch_payload = {
            "batch_id": batch_id,
            "batch_index": b_idx + 1,
            "total_batches": num_batches,
            "start_slide": start_num,
            "end_slide": end_num,
            "expected_slide_numbers": expected_nums,
            "output_shard_file": output_shard_path,
            "mandatory_vision_slides": vision_slides,
            "mandatory_table_slides": table_slides,
            "assigned_transcripts": assigned_transcripts,
            "instructions": {
                "rule_1_isolation": f"Translate ONLY slides {start_num}..{end_num} ({expected_nums}) -> '{output_shard_path}'. Read ONLY assigned_transcripts (if present). Never edit translated_slides.json.",
                "rule_2_halo": "'halo_prev'/'halo_next' are read-only cluster context; omit them from output JSON.",
                "rule_3_vision_and_tables": f"Call view_file on mandatory_vision_slides={vision_slides}. For mandatory_table_slides={table_slides}, populate exact cell-by-cell 'table_data'.",
                "rule_4_unicode_math": "Use direct Unicode (≥, ≤, ±, ×, °, µ, →); NEVER LaTeX ($...$, \\ge, \\le).",
                "rule_5_ref_note_discipline": f"Use 'ref_note' only on skipped/sparse (<{REF_NOTE_SUPPRESSION_WORD_THRESHOLD}w) slides; if a key formula was unvoiced on a lectured slide, set 'needs_reference_expansion': true.",
                "rule_6_lecture_termination_and_unvoiced_trailing_slides": "On early termination (slide K), trailing slides K+1..N MUST have 'is_skipped': true, 'spoken_lecture': \"\", and textbook 'ref_note'.",
                "rule_7_continuous_global_timestamps": "All 'audio_time_range' values MUST be continuous global timestamps (add global_start_sec offset); NEVER reset to 00:00.",
                "rule_8_section_title_on_slide_one": "Slide 1 MUST have a descriptive 'section_title' so TOC covers opening slides.",
                "rule_9_slide_box_strict_fidelity_and_anti_enrichment": "Track 2 'bullets' must be a strict 1:1 translation of raw slide lines; NEVER leak spoken audio or external memory into bullets.",
                "rule_10_direct_pamphlet_voice_and_zero_third_person_attribution": "Track 1 'spoken_lecture' uses direct textbook voice (0 occurrences of 'استاد', no colloquial filler, no routine English word parentheses).",
                "rule_11_subtractive_spoken_lecture_and_silent_suppression": "Subtractive synthesis: omit slide-reading paraphrases from 'spoken_lecture' (set \"\" if no unique pearls); EGM credits Track 1 ∪ Track 2.",
                "rule_12_strict_audio_grounding_zero_hallucination": "Closed-world Track 1: record ONLY concepts/drugs/dosages actually stated in assigned audio transcripts.",
                "rule_13_table_authenticity_law": "Populate 'table_data' ONLY when raw slide has a native/image table; never fabricate synthetic tables.",
                "rule_14_visual_schematic_series_protocol": "Visual/diagram slides with 0 bullets must explain the spoken or objective OCR mechanism in 'spoken_lecture'.",
            },
            "halo_prev": halo_prev,
            "slides": slim_target_slice,
            "halo_next": halo_next,
        }

        with open(os.path.join(batches_dir, raw_batch_filename), "w", encoding="utf-8") as bf:
            json.dump(batch_payload, bf, ensure_ascii=False, indent=2)

        batch_entries.append({
            "batch_id": batch_id,
            "batch_index": b_idx + 1,
            "start_slide": start_num,
            "end_slide": end_num,
            "slide_count": len(expected_nums),
            "expected_slide_numbers": expected_nums,
            "raw_batch_file": raw_batch_path,
            "output_shard_file": output_shard_path,
            "mandatory_vision_slides": vision_slides,
            "mandatory_table_slides": table_slides,
            "assigned_transcripts": assigned_transcripts,
        })

    # Also check audio chunks for Level-1 parallel audio transcription grouping
    audio_groups = []
    total_audio_chunks = 0
    if os.path.exists(chunks_manifest_path):
        try:
            with open(chunks_manifest_path, "r", encoding="utf-8") as mf:
                c_manifest = json.load(mf)
            chunks_list = c_manifest.get("chunks", []) if isinstance(c_manifest, dict) else c_manifest
            if isinstance(chunks_list, list) and chunks_list:
                total_audio_chunks = len(chunks_list)
                audio_batch_size = 4 if total_audio_chunks > 6 else 3
                for a_idx in range(0, total_audio_chunks, audio_batch_size):
                    sub_chunks = chunks_list[a_idx:a_idx + audio_batch_size]
                    audio_groups.append({
                        "audio_worker_index": (a_idx // audio_batch_size) + 1,
                        "chunk_indices": [c.get("index", i + 1) for i, c in enumerate(sub_chunks, start=a_idx)],
                        "chunk_files": [
                            _to_posix(c.get("file") or c.get("path") or c.get("filename") or "")
                            for c in sub_chunks
                        ],
                        "target_transcript_files": [
                            f"transcripts/part{int(c.get('index', i + 1)):02d}.txt"
                            for i, c in enumerate(sub_chunks, start=a_idx)
                        ],
                    })
        except Exception:
            pass

    multi_agent_mandatory = bool(total_slides > 12 or total_audio_chunks > 2)

    manifest = {
        "schema_version": "5.8.0",
        "raw_slides_source": _to_posix(raw_slides_path),
        "total_slides": total_slides,
        "batch_size": batch_size,
        "halo_size": halo_size,
        "total_batches": num_batches,
        "total_audio_chunks": total_audio_chunks,
        "multi_agent_mandatory": multi_agent_mandatory,
        "audio_transcription_groups": audio_groups,
        "batches": batch_entries,
    }

    manifest_path = os.path.join(batches_dir, "batches_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, ensure_ascii=False, indent=2)

    return manifest


def merge_slide_batches(
    batches_dir: str = "batches",
    raw_slides_path: str = "raw_slides.json",
    output_path: str = "translated_slides.json",
    ref_book_name: str = "رفرنس",
    strict: bool = True,
) -> Dict[str, Any]:
    """
    Validates and merges all `batches/translated_batch_XX_YY.json` shard files into
    `translated_slides.json` with deterministic boundary checks, halo stripping,
    cross-batch `parent_lecture_slide` resolution, and LaTeX math sanitization.
    """
    manifest_path = os.path.join(batches_dir, "batches_manifest.json")
    if not os.path.exists(manifest_path):
        raise FileNotFoundError(
            f"Batches manifest not found at '{manifest_path}'. Run 'run_pipeline.py partition' first."
        )

    with open(manifest_path, "r", encoding="utf-8") as mf:
        manifest = json.load(mf)

    raw_slides = []
    raw_by_num: Dict[int, Dict[str, Any]] = {}
    if os.path.exists(raw_slides_path):
        raw_slides, _ = _load_json_slides(raw_slides_path)
        for rs in raw_slides:
            if "slide_number" in rs:
                raw_by_num[int(rs["slide_number"])] = rs

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    merged_by_num: Dict[int, Dict[str, Any]] = {}
    batch_boundaries: List[Tuple[int, int]] = []

    for b_entry in manifest.get("batches", []):
        batch_id = b_entry["batch_id"]
        shard_file = b_entry["output_shard_file"]
        expected_nums = [int(n) for n in b_entry["expected_slide_numbers"]]
        expected_set = set(expected_nums)

        if len(expected_nums) >= 1:
            batch_boundaries.append((expected_nums[0], expected_nums[-1]))

        if not os.path.exists(shard_file):
            errors.append({
                "code": "MISSING_BATCH_SHARD",
                "batch_id": batch_id,
                "shard_file": shard_file,
                "message": f"Batch output file '{shard_file}' for slides {expected_nums[0]}..{expected_nums[-1]} is missing.",
            })
            continue

        try:
            shard_slides, _ = _load_json_slides(shard_file)
        except Exception as e:
            errors.append({
                "code": "CORRUPT_BATCH_SHARD_JSON",
                "batch_id": batch_id,
                "shard_file": shard_file,
                "message": f"Failed to parse JSON in '{shard_file}': {e}",
            })
            continue

        found_in_batch = set()
        for s_obj in shard_slides:
            if not isinstance(s_obj, dict) or "slide_number" not in s_obj:
                errors.append({
                    "code": "INVALID_SLIDE_OBJECT",
                    "batch_id": batch_id,
                    "message": "Slide entry is missing 'slide_number'.",
                })
                continue

            s_num = int(s_obj["slide_number"])
            if s_num not in expected_set:
                # Strip accidental halo slide inclusion with a warning
                warnings.append({
                    "code": "STRIPPED_OUT_OF_RANGE_HALO_SLIDE",
                    "batch_id": batch_id,
                    "slide_number": s_num,
                    "message": f"Slide {s_num} was outside batch {batch_id} range {expected_nums[0]}..{expected_nums[-1]} (likely a halo slide) and was automatically stripped.",
                })
                continue

            if s_num in found_in_batch or s_num in merged_by_num:
                errors.append({
                    "code": "DUPLICATE_SLIDE_IN_BATCH",
                    "batch_id": batch_id,
                    "slide_number": s_num,
                    "message": f"Duplicate slide_number {s_num} detected in batch {batch_id}.",
                })
                continue

            found_in_batch.add(s_num)
            cleaned_slide = _sanitize_slide_object(s_obj, ref_book_name=ref_book_name)

            # Inherit structural flags from raw_slide if available
            raw_s = raw_by_num.get(s_num)

            # Table Authenticity Law: If raw_slide has no table, forbid synthetic table fabrication
            if raw_s and not _slide_has_table(raw_s) and cleaned_slide.get("table_data") and not cleaned_slide.get("is_reference_table"):
                synth_td = cleaned_slide.pop("table_data")
                headers = []
                rows = []
                if isinstance(synth_td, dict):
                    headers = synth_td.get("headers", [])
                    rows = synth_td.get("rows") or synth_td.get("items", [])
                elif isinstance(synth_td, (list, tuple)) and len(synth_td) == 2:
                    headers, rows = synth_td
                new_bullets = list(cleaned_slide.get("bullets", []))
                for r in rows:
                    if isinstance(r, list):
                        row_str = " | ".join(str(c) for c in r if str(c).strip())
                        if row_str:
                            new_bullets.append(f"• {row_str}")
                cleaned_slide["bullets"] = new_bullets
                warnings.append({
                    "code": "SYNTHETIC_TABLE_CONVERTED_TO_BULLETS",
                    "slide_number": s_num,
                    "message": f"Slide {s_num} fabricated a synthetic table without a native table in raw_slides.json. Converted to structured bullets.",
                })

            if cleaned_slide.get("spoken_lecture"):
                before_spoken = cleaned_slide["spoken_lecture"]
                after_spoken = prune_redundant_slide_reading(cleaned_slide, raw_slide=raw_s)
                cleaned_slide["spoken_lecture"] = after_spoken
                if after_spoken != before_spoken:
                    warnings.append({
                        "code": "SUBTRACTIVE_PRUNING_APPLIED",
                        "batch_id": batch_id,
                        "slide_number": s_num,
                        "words_before": len(before_spoken.split()),
                        "words_after": len(after_spoken.split()),
                        "preview": before_spoken[:120],
                        "message": f"Slide {s_num} spoken_lecture pruned from {len(before_spoken.split())} to {len(after_spoken.split())} words.",
                    })
            if raw_s:
                if _slide_has_table(raw_s) and not _slide_has_valid_translated_table(cleaned_slide):
                    warnings.append({
                        "code": "BATCH_SLIDE_MISSING_TABLE_DATA",
                        "batch_id": batch_id,
                        "slide_number": s_num,
                        "message": f"Slide {s_num} has a table in raw_slides.json but 'table_data' is missing or empty in {shard_file}.",
                    })

            merged_by_num[s_num] = cleaned_slide

        missing_in_batch = sorted(expected_set - found_in_batch)
        if missing_in_batch:
            errors.append({
                "code": "MISSING_SLIDES_IN_BATCH",
                "batch_id": batch_id,
                "missing_slide_numbers": missing_in_batch,
                "message": f"Batch {batch_id} ({shard_file}) is missing expected slides: {missing_in_batch}.",
            })

    # Global 1..N check
    total_expected = int(manifest.get("total_slides", len(raw_by_num)))
    all_expected_nums = list(range(1, total_expected + 1))
    globally_missing = [n for n in all_expected_nums if n not in merged_by_num]
    if globally_missing:
        errors.append({
            "code": "GLOBAL_INDEX_GAP",
            "missing_slides": globally_missing,
            "message": f"Merged slides are missing slide numbers: {globally_missing}",
        })

    merged_slides_sorted = [merged_by_num[n] for n in sorted(merged_by_num.keys())]

    # Auto-synthesize Slide 1 section_title if later slides define sections but Slide 1 lacks it
    if merged_slides_sorted and any(bool(s.get("section_title")) for s in merged_slides_sorted) and not merged_slides_sorted[0].get("section_title"):
        intro_title = merged_slides_sorted[0].get("title_fa") or "مقدمه و کلیات مبحث"
        merged_slides_sorted[0]["section_title"] = intro_title
        warnings.append({
            "code": "TOC_INITIAL_SLIDES_COVERAGE_SYNTHESIZED",
            "slide_number": merged_slides_sorted[0].get("slide_number", 1),
            "synthesized_section_title": intro_title,
            "message": f"Slide 1 lacked 'section_title' while later slides defined sections. Auto-synthesized '{intro_title}' to ensure opening slides 1..M are covered in TOC."
        })

    # Cross-batch boundary & parent_lecture_slide resolution
    for s_obj in merged_slides_sorted:
        s_num = int(s_obj["slide_number"])
        parent_num = s_obj.get("parent_lecture_slide")
        if parent_num is not None:
            try:
                p_int = int(parent_num)
            except (ValueError, TypeError):
                errors.append({
                    "code": "INVALID_PARENT_LECTURE_SLIDE",
                    "slide_number": s_num,
                    "message": f"Slide {s_num} has non-integer parent_lecture_slide={parent_num}.",
                })
                continue

            if p_int >= s_num or p_int < 1 or p_int not in merged_by_num:
                errors.append({
                    "code": "OUT_OF_BOUNDS_PARENT_LECTURE_SLIDE",
                    "slide_number": s_num,
                    "parent_lecture_slide": p_int,
                    "message": f"Slide {s_num} points to invalid parent_lecture_slide {p_int} (must be 1 <= parent < {s_num}).",
                })
                continue

            # Resolve transitive parent chain (e.g., 13 -> 12 -> 11 resolves to root 11)
            visited = {s_num}
            curr_p = p_int
            while curr_p in merged_by_num and merged_by_num[curr_p].get("parent_lecture_slide") is not None:
                next_p = int(merged_by_num[curr_p]["parent_lecture_slide"])
                if next_p in visited or next_p >= curr_p or next_p < 1:
                    break
                visited.add(curr_p)
                curr_p = next_p
            if curr_p != p_int:
                s_obj["parent_lecture_slide"] = curr_p
                warnings.append({
                    "code": "RESOLVED_TRANSITIVE_CLUSTER_PARENT",
                    "slide_number": s_num,
                    "original_parent": p_int,
                    "resolved_root_parent": curr_p,
                    "message": f"Normalized transitive parent_lecture_slide on slide {s_num}: {p_int} -> {curr_p}.",
                })

    # Check adjacent batch boundaries for accidental duplicate spoken_lecture text
    for i in range(len(batch_boundaries) - 1):
        prev_end = batch_boundaries[i][1]
        next_start = batch_boundaries[i + 1][0]
        if prev_end in merged_by_num and next_start in merged_by_num:
            s_prev = merged_by_num[prev_end]
            s_next = merged_by_num[next_start]
            lec_prev = (s_prev.get("spoken_lecture") or "").strip()
            lec_next = (s_next.get("spoken_lecture") or "").strip()
            if len(lec_prev) > 80 and lec_prev == lec_next and not s_next.get("parent_lecture_slide"):
                root_parent = s_prev.get("parent_lecture_slide") or prev_end
                s_next["parent_lecture_slide"] = root_parent
                warnings.append({
                    "code": "DEDUPLICATED_BOUNDARY_SPOKEN_LECTURE",
                    "boundary": [prev_end, next_start],
                    "message": (
                        f"Slide {next_start} (start of batch {i+2}) had identical spoken_lecture to slide {prev_end} "
                        f"(end of batch {i+1}); linked parent_lecture_slide={root_parent} to prevent duplicate rendering."
                    ),
                })

    # Check for chunk-relative timestamp resets (e.g. 00:00 on slide 25)
    from text_utils import extract_timestamps, format_seconds_to_time
    max_time_sec = 0
    for s_obj in merged_slides_sorted:
        s_num = int(s_obj.get("slide_number", 0))
        time_str = s_obj.get("audio_time_range") or s_obj.get("audio_time")
        if time_str:
            ts_list = extract_timestamps(str(time_str))
            if ts_list:
                s_st = ts_list[0]
                has_xref = bool(s_obj.get("cross_references"))
                if s_num >= 5 and s_st < 180 and max_time_sec >= 480 and not has_xref:
                    warnings.append({
                        "code": "CHUNK_RELATIVE_TIMESTAMP_RESET",
                        "slide_number": s_num,
                        "timestamp": str(time_str),
                        "max_preceding_time": format_seconds_to_time(max_time_sec),
                        "message": (
                            f"Slide {s_num} timestamp ('{time_str}') resets to near 00:00 while preceding slides reached "
                            f"{format_seconds_to_time(max_time_sec)}. Likely chunk-relative timing. Convert to global continuous time."
                        )
                    })
                max_time_sec = max(max_time_sec, s_st)

    # Detect lecture termination and hallucinated trailing lecture displacement
    term_slide_num = detect_lecture_termination_slide(merged_slides_sorted)

    if term_slide_num is not None:
        earlier_lectures = {}
        for s_obj in merged_slides_sorted:
            s_num = int(s_obj.get("slide_number", 0))
            if s_num < term_slide_num:
                spk = (s_obj.get("spoken_lecture") or "").strip()
                if len(spk) >= 30:
                    earlier_lectures[s_num] = spk

        for s_obj in merged_slides_sorted:
            s_num = int(s_obj.get("slide_number", 0))
            if s_num > term_slide_num:
                spk = (s_obj.get("spoken_lecture") or "").strip()
                if spk:
                    for prev_n, prev_spk in earlier_lectures.items():
                        if spk == prev_spk or (len(spk) > 40 and spk in prev_spk) or (len(prev_spk) > 40 and prev_spk in spk):
                            errors.append({
                                "code": "HALLUCINATED_TRAILING_LECTURE_DISPLACEMENT",
                                "slide_number": s_num,
                                "source_slide": prev_n,
                                "message": (
                                    f"Slide {s_num} occurs after lecture termination at Slide {term_slide_num}, but hallucinates/copies "
                                    f"earlier spoken lecture from Slide {prev_n}! Unvoiced trailing slides must have 'is_skipped': true and 'spoken_lecture': \"\"."
                                )
                            })
                            break

    status = "PASSED" if not errors else "FAILED"
    report = {
        "status": status,
        "total_expected_slides": total_expected,
        "total_merged_slides": len(merged_slides_sorted),
        "output_path": _to_posix(output_path),
        "errors": errors,
        "warnings": warnings,
    }

    report_path = os.path.join(batches_dir, "merge_report.json")
    with open(report_path, "w", encoding="utf-8") as rf:
        json.dump(report, rf, ensure_ascii=False, indent=2)

    if not errors or not strict:
        with open(output_path, "w", encoding="utf-8") as out_f:
            json.dump(merged_slides_sorted, out_f, ensure_ascii=False, indent=2)

    return report


def run_qa_preflight_and_validate(
    raw_slides_path: str = "raw_slides.json",
    translated_path: str = "translated_slides.json",
    batches_dir: str = "batches",
    qa_report_path: str = "qa_audit_report.json",
    require_report: bool = False,
) -> Dict[str, Any]:
    """
    Builds the QA Critic Subagent Target Checklist (`batches/qa_target_dossier.json`)
    by cross-checking `raw_slides.json` and `translated_slides.json`, and validates
    `qa_audit_report.json` if `require_report=True` or if the report file exists.
    """
    if not os.path.exists(raw_slides_path):
        raise FileNotFoundError(f"Raw slides not found: {raw_slides_path}")
    if not os.path.exists(translated_path):
        raise FileNotFoundError(f"Translated slides not found: {translated_path}")

    raw_slides, _ = _load_json_slides(raw_slides_path)
    trans_slides, _ = _load_json_slides(translated_path)

    raw_by_num = {int(s["slide_number"]): s for s in raw_slides if "slide_number" in s}
    trans_by_num = {int(s["slide_number"]): s for s in trans_slides if "slide_number" in s}

    table_audit_targets = []
    visual_audit_targets = []
    structural_issues = []

    for s_num in sorted(raw_by_num.keys()):
        r_s = raw_by_num[s_num]
        t_s = trans_by_num.get(s_num)
        if not t_s:
            structural_issues.append({
                "slide_number": s_num,
                "issue": "MISSING_TRANSLATED_SLIDE",
                "detail": f"Slide {s_num} is missing from {translated_path}.",
            })
            continue

        has_raw_tbl = _slide_has_table(r_s)
        has_trans_tbl = _slide_has_valid_translated_table(t_s)
        if has_raw_tbl or has_trans_tbl:
            table_audit_targets.append({
                "slide_number": s_num,
                "raw_has_table": has_raw_tbl,
                "translated_has_table_data": has_trans_tbl,
                "image_path": _resolve_slide_image_path(r_s, s_num),
            })
            if has_raw_tbl and not has_trans_tbl:
                structural_issues.append({
                    "slide_number": s_num,
                    "issue": "RAW_TABLE_NOT_FORMATTED_AS_TABLE",
                    "detail": f"Slide {s_num} contains a table in the presentation, but 'table_data' is missing or empty in translated_slides.json.",
                })

        if _slide_needs_vision(r_s):
            visual_audit_targets.append({
                "slide_number": s_num,
                "image_path": _resolve_slide_image_path(r_s, s_num),
                "is_image_only": bool(r_s.get("is_image_only")),
                "has_tables": has_raw_tbl,
            })

    # Identify batch boundary pairs if batches_manifest.json exists
    boundary_pairs = []
    manifest_path = os.path.join(batches_dir, "batches_manifest.json")
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                m_data = json.load(mf)
            b_list = m_data.get("batches", [])
            for i in range(len(b_list) - 1):
                boundary_pairs.append([b_list[i]["end_slide"], b_list[i + 1]["start_slide"]])
        except Exception:
            pass

    # Audit ref_note density on lectured slides
    lectured_with_ref = []
    total_lectured_count = 0
    for s_num, t_s in trans_by_num.items():
        is_skip = bool(t_s.get("is_skipped") or t_s.get("unvoiced") or t_s.get("skipped_by_professor"))
        spk_words = len(t_s.get("spoken_lecture", "").split())
        needs_exp = bool(t_s.get("needs_reference_expansion"))
        if not is_skip and spk_words >= REF_NOTE_SUPPRESSION_WORD_THRESHOLD:
            total_lectured_count += 1
            if t_s.get("ref_note", "").strip() and not needs_exp:
                lectured_with_ref.append(s_num)

    ref_note_proliferation_flag = (
        total_lectured_count >= 4 and (len(lectured_with_ref) / total_lectured_count) > 0.25
    )
    if ref_note_proliferation_flag:
        structural_issues.append({
            "slide_number": lectured_with_ref[0] if lectured_with_ref else 0,
            "issue": "EXCESSIVE_REF_NOTE_PROLIFERATION",
            "detail": f"{len(lectured_with_ref)} of {total_lectured_count} lectured slides have 'ref_note'. 'ref_note' is strictly reserved for skipped or sparse-lecture slides (<30-40 words). Affected: {lectured_with_ref}",
        })

    # Build Risk-Based Focused Audit Packets (T-03)
    import random
    base_dir = os.path.dirname(os.path.abspath(translated_path)) or "."
    gate_flagged_map: Dict[int, List[Dict[str, Any]]] = {}
    for diag_name in ("alignment_diagnostic_slides.json", "alignment_diagnostic_lecture.json"):
        for cand_path in (diag_name, os.path.join(base_dir, diag_name)):
            if os.path.exists(cand_path):
                try:
                    with open(cand_path, "r", encoding="utf-8") as dgf:
                        d_json = json.load(dgf)
                    for bucket in ("errors", "warnings", "review_items"):
                        for item in d_json.get(bucket, []) or []:
                            sn = item.get("slide_number")
                            if sn is not None:
                                gate_flagged_map.setdefault(int(sn), []).append({
                                    "source": diag_name,
                                    "severity": bucket.rstrip("s"),
                                    "type": item.get("error_type") or item.get("warning_type") or item.get("type") or "",
                                    "message": str(item.get("message", ""))[:200],
                                })
                except Exception:
                    pass
                break

    for si in structural_issues:
        sn = si.get("slide_number")
        if sn:
            gate_flagged_map.setdefault(int(sn), []).append({
                "source": "qa_preflight",
                "severity": "error",
                "type": si.get("issue", ""),
                "message": si.get("detail", ""),
            })

    high_risk_vision_targets = []
    clinical_fact_audit_slides = []
    for s_num in sorted(raw_by_num.keys()):
        r_s = raw_by_num[s_num]
        t_s = trans_by_num.get(s_num, {})
        if r_s.get("has_image_table") or r_s.get("ocr_uncertain") or (s_num in gate_flagged_map and _slide_needs_vision(r_s)):
            high_risk_vision_targets.append({
                "slide_number": s_num,
                "image_path": _resolve_slide_image_path(r_s, s_num),
                "has_image_table": bool(r_s.get("has_image_table")),
                "ocr_uncertain": bool(r_s.get("ocr_uncertain")),
            })

        r_txt = " ".join([str(r_s.get("title_raw", ""))] + [str(l) for l in (r_s.get("text_lines") or [])])
        r_facts = extract_clinical_facts(r_txt)
        t_parts = [str(t_s.get("title_fa", "")), str(t_s.get("spoken_lecture", ""))]
        for b in (t_s.get("bullets") or []):
            if isinstance(b, dict):
                t_parts.append(f"{b.get('lead', '')} {b.get('text') or b.get('body') or ''}")
            else:
                t_parts.append(str(b))
        t_facts = extract_clinical_facts(" ".join(t_parts))
        has_critical_facts = any(
            r_facts.get(k) or t_facts.get(k)
            for k in ("dosages", "lab_values", "inequalities")
        )
        if has_critical_facts:
            clinical_fact_audit_slides.append({
                "slide_number": s_num,
                "raw_facts": {k: sorted(r_facts[k]) for k in ("dosages", "lab_values", "inequalities") if r_facts.get(k)},
                "translated_facts": {k: sorted(t_facts[k]) for k in ("dosages", "lab_values", "inequalities") if t_facts.get(k)},
                "bullets_or_table_preview": t_parts[2:5] if t_s.get("bullets") else (["[table_data present]"] if t_s.get("table_data") else []),
            })

    boundary_packet_pairs = []
    for end_s, start_s in boundary_pairs:
        s_end_obj = trans_by_num.get(end_s, {})
        s_start_obj = trans_by_num.get(start_s, {})
        boundary_packet_pairs.append({
            "pair": [end_s, start_s],
            "end_slide_summary": {
                "slide_number": end_s,
                "title_fa": s_end_obj.get("title_fa", ""),
                "spoken_preview": str(s_end_obj.get("spoken_lecture", ""))[:120],
            },
            "start_slide_summary": {
                "slide_number": start_s,
                "title_fa": s_start_obj.get("title_fa", ""),
                "parent_lecture_slide": s_start_obj.get("parent_lecture_slide"),
                "spoken_preview": str(s_start_obj.get("spoken_lecture", ""))[:120],
            },
        })

    already_targeted = (
        set(gate_flagged_map.keys())
        | {v["slide_number"] for v in high_risk_vision_targets}
        | {c["slide_number"] for c in clinical_fact_audit_slides}
    )
    remaining_nums = sorted(n for n in raw_by_num.keys() if n not in already_targeted)
    spot_check_sample = []
    if remaining_nums:
        k_sample = min(len(remaining_nums), max(3, min(6, math.ceil(len(raw_by_num) * 0.10))))
        sampled_nums = sorted(random.Random(len(raw_by_num)).sample(remaining_nums, k_sample))
        for sn in sampled_nums:
            t_s = trans_by_num.get(sn, {})
            spot_check_sample.append({
                "slide_number": sn,
                "title_fa": t_s.get("title_fa", ""),
                "bullets_count": len(t_s.get("bullets") or []),
                "spoken_words": len(str(t_s.get("spoken_lecture", "")).split()),
            })

    focused_audit_packets = {
        "gate_flagged_slides": [{"slide_number": sn, "issues": iss} for sn, iss in sorted(gate_flagged_map.items())],
        "high_risk_vision_targets": high_risk_vision_targets,
        "clinical_fact_audit_slides": clinical_fact_audit_slides,
        "batch_boundary_pairs": boundary_packet_pairs,
        "spot_check_sample": spot_check_sample,
    }

    os.makedirs(batches_dir, exist_ok=True)
    dossier = {
        "total_raw_slides": len(raw_by_num),
        "total_translated_slides": len(trans_by_num),
        "focused_audit_packets": focused_audit_packets,
        "table_audit_targets": table_audit_targets,
        "visual_audit_targets": visual_audit_targets,
        "ref_note_audit": {
            "total_lectured_slides": total_lectured_count,
            "lectured_slides_with_ref_note": lectured_with_ref,
            "proliferation_ratio": (len(lectured_with_ref) / total_lectured_count) if total_lectured_count else 0.0,
            "excessive_proliferation_flag": ref_note_proliferation_flag,
        },
        "batch_boundary_pairs": boundary_pairs,
        "preflight_structural_issues": structural_issues,
        "qa_report_expected_path": _to_posix(qa_report_path),
        "qa_report_schema": {
            "status": "PASSED or NEEDS_FIXES",
            "total_slides_audited": len(raw_by_num),
            "table_slides_verified": [t["slide_number"] for t in table_audit_targets],
            "defects": [
                {
                    "slide_number": 0,
                    "category": "TABLE_FORMAT | SLIDE_ALIGNMENT | NUMERICAL_OMISSION | LECTURE_FIDELITY | BOUNDARY_DRIFT | REF_NOTE_PROLIFERATION",
                    "severity": "ERROR | WARNING",
                    "description": "Exact explanation of defect",
                    "remediation": "Exact fix required in translated_slides.json",
                }
            ],
        },
    }

    dossier_path = os.path.join(batches_dir, "qa_target_dossier.json")
    with open(dossier_path, "w", encoding="utf-8") as df:
        json.dump(dossier, df, ensure_ascii=False, indent=2)

    qa_report_valid = False
    qa_report_status = "MISSING"
    qa_defects = []

    if os.path.exists(qa_report_path):
        try:
            with open(qa_report_path, "r", encoding="utf-8") as qf:
                q_data = json.load(qf)
            qa_report_status = str(q_data.get("status", "UNKNOWN")).upper()
            qa_defects = q_data.get("defects", [])
            error_defects = [d for d in qa_defects if str(d.get("severity", "ERROR")).upper() == "ERROR"]
            if qa_report_status == "PASSED" and not error_defects and not structural_issues:
                qa_report_valid = True
        except Exception as e:
            qa_report_status = f"INVALID_JSON: {e}"

    return {
        "dossier_path": _to_posix(dossier_path),
        "preflight_issues_count": len(structural_issues),
        "preflight_issues": structural_issues,
        "table_targets_count": len(table_audit_targets),
        "visual_targets_count": len(visual_audit_targets),
        "qa_report_exists": os.path.exists(qa_report_path),
        "qa_report_status": qa_report_status,
        "qa_report_valid": qa_report_valid,
        "qa_defects": qa_defects,
        "passed": (len(structural_issues) == 0) and (qa_report_valid if require_report else True),
    }


def validate_shard(raw_batch_path: str, shard_path: str) -> Dict[str, Any]:
    """
    Fast local shard validator (< 0.2s, 0 tokens) for writing subagents.
    Checks expected slide coverage, schema validity, and per-slide alignment gates
    before merge-batches is run.
    """
    from verify_slide_alignment import validate_slide_schema, check_slide_pair

    if not os.path.exists(raw_batch_path):
        raise FileNotFoundError(f"Raw batch file not found: {raw_batch_path}")
    if not os.path.exists(shard_path):
        raise FileNotFoundError(f"Translated shard file not found: {shard_path}")

    with open(raw_batch_path, "r", encoding="utf-8") as rf:
        raw_batch = json.load(rf)
    raw_slides = raw_batch.get("slides", [])
    raw_by_num = {int(s["slide_number"]): s for s in raw_slides if "slide_number" in s}
    expected_nums = [int(n) for n in raw_batch.get("expected_slide_numbers", sorted(raw_by_num.keys()))]
    expected_set = set(expected_nums)

    shard_slides, _ = _load_json_slides(shard_path)
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    seen_nums = set()

    for s_obj in shard_slides:
        if not isinstance(s_obj, dict) or "slide_number" not in s_obj:
            errors.append({"slide_number": 0, "error_type": "SCHEMA_VALIDATION_ERROR", "message": "Slide entry missing 'slide_number'."})
            continue
        s_num = int(s_obj["slide_number"])
        if s_num not in expected_set:
            errors.append({"slide_number": s_num, "error_type": "OUT_OF_RANGE_HALO_SLIDE", "message": f"Slide {s_num} is outside expected batch {expected_nums}."})
            continue
        if s_num in seen_nums:
            errors.append({"slide_number": s_num, "error_type": "DUPLICATE_SLIDE_IN_BATCH", "message": f"Duplicate slide {s_num} in shard."})
            continue
        seen_nums.add(s_num)

        cleaned = _sanitize_slide_object(s_obj)
        schema_errs = validate_slide_schema(cleaned, idx=s_num)
        for se in schema_errs:
            errors.append({"slide_number": s_num, "error_type": "SCHEMA_VALIDATION_ERROR", "message": se})

        raw_s = raw_by_num.get(s_num)
        if raw_s:
            pair_issues = check_slide_pair(raw_s, cleaned, allow_review=False)
            for iss in pair_issues:
                if iss.get("severity") == "error":
                    errors.append(iss)
                else:
                    warnings.append(iss)

    missing_nums = sorted(expected_set - seen_nums)
    if missing_nums:
        errors.append({
            "slide_number": missing_nums[0],
            "error_type": "MISSING_SLIDES_IN_BATCH",
            "message": f"Shard is missing expected slides: {missing_nums}",
        })

    return {
        "status": "PASSED" if not errors else "FAILED",
        "errors": errors,
        "warnings": warnings,
        "checked_slides": len(seen_nums),
    }


def main():
    parser = argparse.ArgumentParser(description="Multi-Agent Batch Partitioner, Merger, and QA Orchestrator")
    sub = parser.add_subparsers(dest="subcommand")

    p_part = sub.add_parser("partition", help="Partition raw_slides.json into isolated batches with Context Halo")
    p_part.add_argument("--raw", default="raw_slides.json", help="Path to raw_slides.json")
    p_part.add_argument("--batches-dir", default="batches", help="Directory for batch specs and shards")
    p_part.add_argument("--batch-size", type=int, default=12, help="Number of slides per batch (default: 12)")
    p_part.add_argument("--halo-size", type=int, default=1, help="Number of read-only context halo slides (default: 1)")
    p_part.add_argument("--img-dir", default="slide_images", help="Slide images directory")
    p_part.add_argument("--chunks-manifest", default="chunks_manifest.json", help="Audio chunks manifest path")
    p_part.add_argument("--transcripts-dir", default="transcripts", help="Directory containing partXX.txt transcripts for deterministic batch routing")

    p_merge = sub.add_parser("merge-batches", help="Validate and merge translated batch shards into translated_slides.json")
    p_merge.add_argument("--batches-dir", default="batches", help="Directory containing batch shards")
    p_merge.add_argument("--raw", default="raw_slides.json", help="Path to raw_slides.json")
    p_merge.add_argument("--output", default="translated_slides.json", help="Output path for merged translated_slides.json")
    p_merge.add_argument("--ref-book", default="رفرنس", help="Reference book name for ref_note sanitization")
    p_merge.add_argument("--no-strict", action="store_true", help="Write output even if non-fatal batch errors exist")

    p_qa = sub.add_parser("qa-check", help="Generate QA target dossier and validate qa_audit_report.json")
    p_qa.add_argument("--raw", default="raw_slides.json", help="Path to raw_slides.json")
    p_qa.add_argument("--translated", default="translated_slides.json", help="Path to translated_slides.json")
    p_qa.add_argument("--batches-dir", default="batches", help="Directory for QA target dossier")
    p_qa.add_argument("--qa-report", default="qa_audit_report.json", help="Path to QA Critic Subagent JSON report")
    p_qa.add_argument("--require-report", action="store_true", help="Fail with exit code 1 if qa_audit_report.json is missing or not PASSED")

    p_val = sub.add_parser("validate-shard", help="Fast local validation of a translated batch shard before merge")
    p_val.add_argument("--raw-batch", required=True, help="Path to batches/batch_XX_YY_raw.json")
    p_val.add_argument("--shard", required=True, help="Path to batches/translated_batch_XX_YY.json")

    args = parser.parse_args()
    if args.subcommand == "partition":
        manifest = partition_slides(
            raw_slides_path=args.raw,
            batches_dir=args.batches_dir,
            batch_size=args.batch_size,
            halo_size=args.halo_size,
            img_dir=args.img_dir,
            chunks_manifest_path=args.chunks_manifest,
            transcripts_dir=args.transcripts_dir,
        )
        print(f"✅ Partitioned {manifest['total_slides']} slides into {manifest['total_batches']} isolated batches (batch_size={manifest['batch_size']}, halo={manifest['halo_size']}).")
        print(f"   Manifest written to: {_to_posix(os.path.join(args.batches_dir, 'batches_manifest.json'))}")
        for b in manifest["batches"]:
            print(
                f"   • {b['batch_id']} (Slides {b['start_slide']}..{b['end_slide']}) -> "
                f"Input: {b['raw_batch_file']} | Target Output: {b['output_shard_file']} "
                f"[Vision: {b['mandatory_vision_slides']}, Tables: {b['mandatory_table_slides']}]"
            )
        if manifest["audio_transcription_groups"]:
            print(f"   🎙️ Audio Parallel Groups ({manifest['total_audio_chunks']} chunks -> {len(manifest['audio_transcription_groups'])} subagent groups):")
            for ag in manifest["audio_transcription_groups"]:
                print(f"     - Audio Subagent {ag['audio_worker_index']}: chunks {ag['chunk_indices']} -> {ag['target_transcript_files']}")
        sys.exit(0)

    elif args.subcommand == "merge-batches":
        report = merge_slide_batches(
            batches_dir=args.batches_dir,
            raw_slides_path=args.raw,
            output_path=args.output,
            ref_book_name=args.ref_book,
            strict=not args.no_strict,
        )
        if report["warnings"]:
            print(f"⚠️ Merge completed with {len(report['warnings'])} warning(s):")
            for w in report["warnings"]:
                print(f"   - [{w['code']}] {w['message']}")
        if report["status"] == "PASSED":
            print(f"✅ Successfully merged {report['total_merged_slides']}/{report['total_expected_slides']} slides into '{report['output_path']}'.")
            sys.exit(0)
        else:
            print(f"❌ Merge FAILED with {len(report['errors'])} error(s):")
            for err in report["errors"]:
                print(f"   - [{err['code']}] {err['message']}")
            sys.exit(1)

    elif args.subcommand == "qa-check":
        res = run_qa_preflight_and_validate(
            raw_slides_path=args.raw,
            translated_path=args.translated,
            batches_dir=args.batches_dir,
            qa_report_path=args.qa_report,
            require_report=args.require_report,
        )
        print(f"🔎 QA Target Dossier generated at: {res['dossier_path']}")
        print(f"   • Table Slides to Audit : {res['table_targets_count']}")
        print(f"   • Visual Slides to Audit: {res['visual_targets_count']}")
        if res["preflight_issues"]:
            print(f"❌ Preflight Structural Issues Found ({res['preflight_issues_count']}):")
            for iss in res["preflight_issues"]:
                print(f"   - Slide {iss['slide_number']} [{iss['issue']}]: {iss['detail']}")
        if res["qa_report_exists"]:
            print(f"📋 QA Critic Report ('{args.qa_report}'): status={res['qa_report_status']}, valid={res['qa_report_valid']}")
            for d in res["qa_defects"]:
                print(f"   - Slide {d.get('slide_number')} [{d.get('severity', 'ERROR')}/{d.get('category', 'QA')}]: {d.get('description')}")
        elif args.require_report:
            print(f"❌ Required QA Critic Report '{args.qa_report}' is missing! Invoke the QA Critic Subagent first.")
        sys.exit(0 if res["passed"] else 1)

    elif args.subcommand == "validate-shard":
        res = validate_shard(args.raw_batch, args.shard)
        if res["status"] == "PASSED":
            print(f"✅ Shard '{args.shard}' PASSED ({res['checked_slides']} slides, {len(res['warnings'])} warning(s)).")
            sys.exit(0)
        else:
            print(f"❌ Shard '{args.shard}' FAILED with {len(res['errors'])} error(s):")
            for err in res["errors"]:
                print(f"   - Slide {err.get('slide_number', 0)} [{err.get('error_type', 'ERROR')}]: {err.get('message')}")
            sys.exit(1)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
