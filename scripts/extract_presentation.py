#!/usr/bin/env python3
"""
extract_presentation.py: Universal dual-engine presentation extractor for medical study guides.
Supports both PowerPoint (.pptx) and PDF (.pdf) presentations with strict 1-to-1 Page Index Invariance.

Usage:
    uv run --with python-pptx --with pymupdf python extract_presentation.py --input presentation.pdf --output raw_slides.json [--img-dir ./slide_images]
"""

import os
import sys
import json
import argparse
import re
import subprocess

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from text_utils import sanitize_presentation_text

_OCR_ENGINE = None

def get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _OCR_ENGINE = RapidOCR()
        except Exception:
            _OCR_ENGINE = False
    return _OCR_ENGINE if _OCR_ENGINE is not False else None

def run_ocr_on_image(img_path: str):
    """
    Runs targeted OCR on rendered slide image to extract embedded labels/captions/table text.
    Returns (lines, mean_confidence, is_confident, is_uncertain).
    A solid OCR detection requires mean_confidence >= 0.60 and meaningful alphanumeric tokens >= 2,
    or at least one high-confidence token (>= 0.70).
    Marginal detections (0.35 <= conf < 0.60 or single token) are flagged as uncertain.
    """
    if not img_path or not os.path.exists(img_path):
        return [], 0.0, False, False
    engine = get_ocr_engine()
    if not engine:
        return [], 0.0, False, False
    try:
        results, _ = engine(img_path)
        if not results:
            return [], 0.0, False, False
        lines = []
        confidences = []
        substantive_tokens = []
        for item in results:
            txt = str(item[1]).strip()
            conf = float(item[2])
            if conf >= 0.35 and len(txt) >= 2:
                lines.append(txt)
                confidences.append(conf)
                sub_toks = re.findall(r'[a-zA-Z0-9\u0600-\u06FF]{2,}', txt)
                substantive_tokens.extend(sub_toks)
        if not lines:
            return [], 0.0, False, False
        mean_conf = sum(confidences) / max(1, len(confidences))
        is_confident = (mean_conf >= 0.60 and len(substantive_tokens) >= 2) or any(c >= 0.70 for c in confidences)
        is_uncertain = not is_confident and len(lines) > 0
        return lines, mean_conf, is_confident, is_uncertain
    except Exception:
        return [], 0.0, False, False

def convert_image_to_png(src_path: str, dst_path: str = None) -> str:
    """
    Converts vector, metafile, and specialized image formats (WMF, EMF, SVG, WebP, TIFF, BMP)
    to standard high-resolution PNG.
    Returns path to converted PNG if successful, or original path/None on failure.
    """
    if not src_path or not os.path.exists(src_path):
        return None
    base, ext = os.path.splitext(src_path)
    ext_l = ext.lower()
    if ext_l == ".png":
        return src_path
        
    if not dst_path:
        dst_path = base + ".png"
        
    # 1. Try Pillow (supports WMF via WmfImagePlugin, WebP, TIFF, BMP)
    try:
        from PIL import Image, WmfImagePlugin
        with Image.open(src_path) as img:
            img.convert("RGB").save(dst_path, "PNG")
            if os.path.exists(dst_path):
                return dst_path
    except Exception:
        pass

    # 2. Try PyMuPDF (supports SVG, PDF, and various image formats)
    try:
        import pymupdf
        doc = pymupdf.open(src_path)
        if len(doc) > 0:
            pix = doc[0].get_pixmap(dpi=150)
            pix.save(dst_path)
            if os.path.exists(dst_path):
                return dst_path
    except Exception:
        pass

    # 3. Windows Native fallback: System.Drawing via PowerShell (native support for WMF, EMF, BMP, etc.)
    if sys.platform == "win32":
        try:
            ps_script = (
                f"Add-Type -AssemblyName System.Drawing; "
                f"$img = [System.Drawing.Image]::FromFile('{os.path.abspath(src_path)}'); "
                f"$img.Save('{os.path.abspath(dst_path)}', [System.Drawing.Imaging.ImageFormat]::Png); "
                f"$img.Dispose();"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
                timeout=15
            )
            if os.path.exists(dst_path):
                return dst_path
        except Exception:
            pass

    return src_path

def create_composite_image(image_paths: list, output_path: str) -> str | None:
    """
    Vertically stitches multiple image slices (e.g. multi-part tables or split diagrams)
    into a single unified composite PNG in reading order.
    """
    if not image_paths or not output_path:
        return None
    valid_paths = [p for p in image_paths if p and os.path.exists(p)]
    if not valid_paths:
        return None
    if len(valid_paths) == 1:
        return valid_paths[0]
        
    try:
        from PIL import Image
        images = []
        for p in valid_paths:
            png_p = convert_image_to_png(p)
            im = Image.open(png_p if (png_p and os.path.exists(png_p)) else p)
            images.append(im.convert("RGB"))
            
        max_w = max(im.width for im in images)
        total_h = sum(im.height for im in images)
        composite = Image.new("RGB", (max_w, total_h), color=(255, 255, 255))
        y_offset = 0
        for im in images:
            x_offset = (max_w - im.width) // 2
            composite.paste(im, (x_offset, y_offset))
            y_offset += im.height
            im.close()
            
        composite.save(output_path, "PNG")
        return output_path
    except Exception as e:
        sys.stderr.write(f"WARNING: Failed to stitch composite image to {output_path}: {e}\n")
        return None

def render_pptx_slides_to_images(pptx_path: str, img_dir: str) -> bool:
    """
    Attempts full-slide rendering of PPTX presentations to high-resolution PNGs (slide_01.png, ...)
    via Windows PowerPoint COM or headless LibreOffice.
    Returns True if full-slide images were generated, False otherwise.
    """
    if not img_dir:
        return False
    os.makedirs(img_dir, exist_ok=True)
    abs_pptx = os.path.abspath(pptx_path)
    abs_img_dir = os.path.abspath(img_dir)
    
    # 1. Try Windows PowerPoint COM automation (Native, highest fidelity)
    try:
        import win32com.client
        ppt = win32com.client.Dispatch("PowerPoint.Application")
        pres = None
        try:
            pres = ppt.Presentations.Open(abs_pptx, ReadOnly=True, Untitled=False, WithWindow=False)
            for idx, slide in enumerate(pres.Slides, 1):
                out_path = os.path.join(abs_img_dir, f"slide_{idx:02d}.png")
                slide.Export(out_path, "PNG", 1920, 1080)
            return True
        finally:
            if pres:
                pres.Close()
            ppt.Quit()
    except Exception:
        pass

    # 2. Try headless LibreOffice conversion to PDF, then render with PyMuPDF
    import shutil
    import subprocess
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice_bin:
        try:
            import tempfile
            with tempfile.TemporaryDirectory() as tmp_dir:
                cmd = [soffice_bin, "--headless", "--convert-to", "pdf", abs_pptx, "--outdir", tmp_dir]
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
                base = os.path.splitext(os.path.basename(abs_pptx))[0]
                converted_pdf = os.path.join(tmp_dir, f"{base}.pdf")
                if os.path.exists(converted_pdf):
                    import pymupdf
                    doc = pymupdf.open(converted_pdf)
                    for idx, page in enumerate(doc, 1):
                        pix = page.get_pixmap(dpi=150)
                        pix.save(os.path.join(abs_img_dir, f"slide_{idx:02d}.png"))
                    return True
        except Exception:
            pass

    return False

TABLE_INDICATOR_KEYWORDS = {
    "table", "classification", "criteria", "staging", "grading",
    "comparison", "جدول", "طبقه‌بندی", "طبقه بندی", "معیارها",
    "معیار", "گرید", "درجه‌بندی", "درجه بندی"
}

def detect_image_table(title: str, text_lines: list, ocr_lines: list, has_images: bool) -> bool:
    """
    Multi-layered detector for image-based tables (screenshots of textbook tables/classifications).
    Combines indicator keywords, Roman numeral classifications (I., II., III.), cell delimiters,
    and multi-column spacing, while strictly preventing standard bulleted lists (1., 2., 3., •)
    from being misclassified as tables.
    """
    if not has_images and not ocr_lines:
        return False
    combined_text = (str(title) + " " + " ".join(text_lines) + " " + " ".join(ocr_lines)).lower()

    # 0. Direct table reference pattern (e.g. Table 404-1, جدول ۴۰۴-۱, Table 15-3)
    if has_images and (re.search(r'\b(?:table\s*[\d\-]+|جدول\s*[\d\-\u06F0-\u06F9]+)\b', combined_text) or "جدول" in combined_text):
        return True

    # 1. Delimiters or multi-column alignment (| or \t or 4+ spaces between words)
    multi_col_rows = 0
    for l in ocr_lines:
        ls = l.strip()
        if "|" in ls or "\t" in ls:
            multi_col_rows += 1
        elif re.search(r'\S+\s{4,}\S+', ls):
            multi_col_rows += 1

    if multi_col_rows >= 2 and len(ocr_lines) >= 3:
        return True

    # 2. Check Roman numerals pattern (I., II., III., IV.) typically used in Harrison classification tables
    roman_count = 0
    for l in ocr_lines:
        ls = l.strip()
        if any(ls.startswith(prefix) for prefix in ("I.", "II.", "III.", "IV.", "V.", "VI.", "VII.", "VIII.")):
            roman_count += 1

    has_table_kw = any(kw in combined_text for kw in TABLE_INDICATOR_KEYWORDS)
    if has_table_kw and roman_count >= 2:
        return True

    # 3. Specific table keywords with multi-column alignment
    if has_table_kw and multi_col_rows >= 1 and len(ocr_lines) >= 3:
        return True

    return False

def extract_pptx(pptx_path, img_dir=None):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    
    prs = Presentation(pptx_path)
    slides_data = []
    
    # Attempt full-slide rendering if img_dir provided
    full_rendered = False
    if img_dir:
        full_rendered = render_pptx_slides_to_images(pptx_path, img_dir)
        
    def iter_slide_shapes(shapes):
        for s in shapes:
            if getattr(s, "shape_type", None) == getattr(MSO_SHAPE_TYPE, "GROUP", 6) and hasattr(s, "shapes"):
                yield from iter_slide_shapes(s.shapes)
            else:
                yield s

    for idx, slide in enumerate(prs.slides):
        slide_num = idx + 1
        title = ""
        text_lines = []
        raw_tables = []
        has_tables = False
        has_images = False
        has_charts = False
        has_smartart = False
        has_standalone_figure = False
        standalone_fig_path = None
        fig_paths = []
        image_extraction_error = False

        # Collect and sort shapes spatially (top-to-bottom, left-to-right)
        all_shapes = list(iter_slide_shapes(slide.shapes))
        shapes_sorted = sorted(
            all_shapes,
            key=lambda s: (round((getattr(s, "top", 0) or 0) / 180000), getattr(s, "left", 0) or 0),
        )

        # Pass 1: Extract text_frames, native tables (raw_tables), charts, and SmartArt
        for shape in shapes_sorted:
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    t = sanitize_presentation_text(p.text.strip())
                    if t:
                        text_lines.append(t)
                        if not title and len(t) < 120 and not t.startswith("•"):
                            title = t
            if shape.has_table:
                has_tables = True
                t_rows = list(shape.table.rows)
                if t_rows:
                    headers = [
                        sanitize_presentation_text(c.text.strip().replace("\n", " "))
                        for c in t_rows[0].cells
                    ]
                    data_rows = [
                        [
                            sanitize_presentation_text(c.text.strip().replace("\n", " "))
                            for c in row.cells
                        ]
                        for row in t_rows[1:]
                    ]
                    raw_tables.append({"headers": headers, "rows": data_rows})
                for row in t_rows:
                    row_txt = [sanitize_presentation_text(cell.text.strip().replace("\n", " ")) for cell in row.cells]
                    text_lines.append(" | ".join(row_txt))
            if getattr(shape, "has_chart", False):
                has_charts = True
            if shape.shape_type == getattr(MSO_SHAPE_TYPE, "SMART_ART", 14):
                has_smartart = True

        # Pass 2: Extract pictures in spatial order with complete text_lines for accurate is_full_bg
        for shape in shapes_sorted:
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or hasattr(shape, "image"):
                # Multi-criteria filtering: skip tiny icons/bullets & full-slide template backgrounds behind text
                img_w, img_h = 0, 0
                if hasattr(shape, "image"):
                    try:
                        img_w, img_h = shape.image.size
                    except Exception:
                        pass
                if img_w == 0 or img_h == 0:
                    img_w = getattr(shape, "width", 0) // 9525
                    img_h = getattr(shape, "height", 0) // 9525
                
                is_tiny = (img_w > 0 and img_h > 0 and (img_w < 150 or img_h < 150 or (img_w * img_h) < 25000))
                shape_w = getattr(shape, "width", 0)
                shape_h = getattr(shape, "height", 0)
                slide_w = getattr(prs, "slide_width", 9144000)
                slide_h = getattr(prs, "slide_height", 6858000)
                is_full_bg = bool(shape_w >= slide_w * 0.80 and shape_h >= slide_h * 0.80 and len(text_lines) >= 3)
                
                if not is_tiny and not is_full_bg:
                    has_images = True
                    if img_dir and hasattr(shape, "image"):
                        try:
                            img_bytes = shape.image.blob
                            ext = shape.image.ext or "png"
                            fig_idx = len(fig_paths) + 1
                            if fig_idx == 1:
                                fig_filename = f"slide_{slide_num:02d}_fig.{ext}"
                                png_name = f"slide_{slide_num:02d}_fig.png"
                            else:
                                fig_filename = f"slide_{slide_num:02d}_fig_{fig_idx:02d}.{ext}"
                                png_name = f"slide_{slide_num:02d}_fig_{fig_idx:02d}.png"
                            fig_path_raw = os.path.join(img_dir, fig_filename)
                            if not os.path.exists(fig_path_raw):
                                with open(fig_path_raw, "wb") as f_img:
                                    f_img.write(img_bytes)
                            if ext.lower() != "png":
                                png_target = os.path.join(img_dir, png_name)
                                conv_path = convert_image_to_png(fig_path_raw, png_target)
                                saved_path = conv_path if (conv_path and os.path.exists(conv_path)) else fig_path_raw
                            else:
                                saved_path = fig_path_raw
                            fig_paths.append(saved_path)
                            if not standalone_fig_path:
                                standalone_fig_path = saved_path
                            has_standalone_figure = True
                        except Exception as e:
                            sys.stderr.write(f"WARNING: Failed to extract shape image on slide {slide_num}: {e}\n")
                            image_extraction_error = True

        # Extract Speaker Notes separately (never mixed into text_lines)
        speaker_notes = ""
        if getattr(slide, "has_notes_slide", False):
            try:
                notes_tf = slide.notes_slide.notes_text_frame
                if notes_tf and notes_tf.text:
                    speaker_notes = sanitize_presentation_text(notes_tf.text.strip())
            except Exception:
                pass

        composite_fig_path = None
        if len(fig_paths) > 1 and img_dir:
            comp_target = os.path.join(img_dir, f"slide_{slide_num:02d}_composite.png")
            composite_fig_path = create_composite_image(fig_paths, comp_target)

        if not title and text_lines:
            title = text_lines[0]
            
        total_chars = sum(len(line) for line in text_lines)
        total_words = sum(len(line.split()) for line in text_lines)
        is_text_empty = (len(text_lines) == 0)
        has_visual_content = bool(has_images or has_charts or has_smartart or has_tables)
        has_visuals = has_visual_content
        is_image_heavy = bool(has_visual_content and total_words < 5)
        
        # Run targeted OCR on visual slides or sparse slides
        ocr_lines = []
        ocr_conf = 0.0
        ocr_confident = False
        ocr_uncertain = False
        candidate_img = None
        ocr_targets = []
        if img_dir:
            full_img = os.path.join(img_dir, f"slide_{slide_num:02d}.png")
            if os.path.exists(full_img):
                candidate_img = full_img
                ocr_targets = [full_img]
            elif fig_paths:
                ocr_targets = [p for p in fig_paths if p and os.path.exists(p)]
                candidate_img = composite_fig_path or (fig_paths[0] if fig_paths else None)
            elif is_text_empty or has_images or has_charts:
                for ext_cand in ("png", "jpg", "jpeg", "wmf", "emf", "webp", "tiff", "tif", "bmp", "svg"):
                    single_img = os.path.join(img_dir, f"slide_{slide_num:02d}_img.{ext_cand}")
                    if os.path.exists(single_img):
                        if ext_cand.lower() != "png":
                            png_target = os.path.join(img_dir, f"slide_{slide_num:02d}_img.png")
                            conv = convert_image_to_png(single_img, png_target)
                            if conv and os.path.exists(conv):
                                candidate_img = conv
                                break
                        candidate_img = single_img
                        break
                if not candidate_img and os.path.exists(img_dir):
                    prefix = f"slide_{slide_num:02d}"
                    for f in sorted(os.listdir(img_dir)):
                        if f.startswith(prefix) and any(f.lower().endswith(f".{x}") for x in ("png", "jpg", "jpeg", "wmf", "emf", "webp", "tiff", "tif", "bmp", "svg")):
                            cand_path = os.path.join(img_dir, f)
                            if not f.lower().endswith(".png"):
                                png_target = os.path.join(img_dir, f"{os.path.splitext(f)[0]}.png")
                                conv = convert_image_to_png(cand_path, png_target)
                                if conv and os.path.exists(conv):
                                    candidate_img = conv
                                    break
                            candidate_img = cand_path
                            break
                if candidate_img:
                    ocr_targets = [candidate_img]

        # Run OCR if visual content exists OR if text is sparse (< 5 words)
        if ocr_targets and (has_visuals or total_words < 5 or is_text_empty):
            all_confs = []
            for target_path in ocr_targets:
                sub_lines, sub_conf, sub_conf_flag, sub_unc_flag = run_ocr_on_image(target_path)
                for l in sub_lines:
                    if l not in ocr_lines:
                        ocr_lines.append(l)
                if sub_conf > 0:
                    all_confs.append(sub_conf)
                if sub_conf_flag:
                    ocr_confident = True
                if sub_unc_flag:
                    ocr_uncertain = True
            if all_confs:
                ocr_conf = sum(all_confs) / len(all_confs)

        has_image_table = detect_image_table(title, text_lines, ocr_lines, has_images)
        if has_image_table:
            has_tables = True
            is_image_heavy = False

        has_image_text = bool(ocr_confident and len(ocr_lines) > 0)
        is_pure_visual = bool(is_text_empty and not has_image_text and has_visual_content and not ocr_uncertain and not has_image_table)
        needs_vision = bool(has_visual_content and total_chars < 50) or is_text_empty or has_charts or has_smartart or ocr_uncertain or has_image_table
            
        slide_meta = {
            "slide_number": slide_num,
            "title_raw": title or f"Slide {slide_num}",
            "text_lines": text_lines,
            "raw_tables": raw_tables,
            "speaker_notes": speaker_notes,
            "ocr_text_lines": ocr_lines,
            "has_images": has_images,
            "has_standalone_figure": has_standalone_figure,
            "fig_path": composite_fig_path or standalone_fig_path,
            "fig_paths": fig_paths,
            "composite_fig_path": composite_fig_path,
            "full_slide_rendered": full_rendered,
            "has_tables": has_tables,
            "has_image_table": has_image_table,
            "has_image_text": has_image_text,
            "is_image_text_bearing": has_image_text,
            "is_pure_visual": is_pure_visual,
            "has_charts": has_charts,
            "has_smartart": has_smartart,
            "is_text_empty": is_text_empty,
            "is_image_only": (is_text_empty and has_visual_content and not has_image_text and not ocr_uncertain and not has_image_table),
            "is_image_heavy": is_image_heavy,
            "needs_vision_inspection": needs_vision,
            "ocr_confidence": ocr_conf,
            "ocr_uncertain": ocr_uncertain,
            "needs_student_review": ocr_uncertain,
            "ocr_hint": "⚠️ Visual table detected via OCR. Agent MUST produce complete table_data." if has_image_table else ("⚠️ Visual text detected via OCR (diagram/micrograph labels). Agent MUST translate labels." if has_image_text else ("⚠️ Pure visual slide without text." if is_pure_visual else "")),
            "img_path": candidate_img,
            "image_extraction_error": image_extraction_error
        }
        if img_dir and not full_rendered:
            slide_meta["render_diagnostic"] = "FULL_SLIDE_RENDER_UNAVAILABLE"
            
        slides_data.append(slide_meta)
        
    return slides_data

def extract_pdf(pdf_path, img_dir=None):
    import pymupdf
    doc = pymupdf.open(pdf_path)
    slides_data = []
    
    if img_dir:
        os.makedirs(img_dir, exist_ok=True)
        
    for idx, page in enumerate(doc):
        slide_num = idx + 1
        text = page.get_text("text", sort=True)
        raw_lines = [sanitize_presentation_text(line.strip()) for line in text.split("\n") if line.strip()]
        
        total_chars = sum(len(line) for line in raw_lines)
        total_words = sum(len(line.split()) for line in raw_lines)
        has_substantive_text = (len(raw_lines) >= 3 or total_words >= 15)

        # Multi-criteria embedded image classification & extraction
        image_list = page.get_images(full=True)
        substantive_images = []
        page_w = page.rect.width if page.rect else 0
        page_h = page.rect.height if page.rect else 0
        page_area = (page_w * page_h) if (page_w > 0 and page_h > 0) else 1

        for img_info in image_list:
            xref = img_info[0]
            try:
                base_img = doc.extract_image(xref)
                if not base_img:
                    continue
                w = base_img.get("width", 0)
                h = base_img.get("height", 0)
                # 1. Skip tiny icons, bullets, small emblems (< 150px or < 25000 px^2)
                if w < 150 or h < 150 or (w * h) < 25000:
                    continue
                
                # 2. Skip full-slide template background wallpapers if substantive text exists
                rects = page.get_image_rects(xref)
                if has_substantive_text and rects:
                    r = rects[0]
                    coverage = (r.width * r.height) / page_area
                    if coverage > 0.80:
                        continue
                elif has_substantive_text and not rects:
                    if w >= 800 and h >= 600 and abs((w / h) - (page_w / page_h)) < 0.15:
                        continue
                        
                y0_pos = rects[0].y0 if rects else float("inf")
                substantive_images.append((y0_pos, xref, base_img))
            except Exception:
                pass

        substantive_images.sort(key=lambda item: item[0])

        # Standalone embedded figure extraction
        standalone_fig_path = None
        has_standalone_figure = False
        fig_paths = []
        if img_dir and substantive_images:
            for s_idx, (_y0, xref_to_extract, base_info) in enumerate(substantive_images):
                try:
                    pix_fig = pymupdf.Pixmap(doc, xref_to_extract)
                    if pix_fig.n >= 5:
                        pix_fig = pymupdf.Pixmap(pymupdf.csRGB, pix_fig)
                    fig_idx = s_idx + 1
                    if fig_idx == 1:
                        fig_filename = f"slide_{slide_num:02d}_fig.png"
                    else:
                        fig_filename = f"slide_{slide_num:02d}_fig_{fig_idx:02d}.png"
                    fig_full_path = os.path.join(img_dir, fig_filename)
                    pix_fig.save(fig_full_path)
                    fig_paths.append(fig_full_path)
                    if not standalone_fig_path:
                        standalone_fig_path = fig_full_path
                    has_standalone_figure = True
                except Exception as e:
                    sys.stderr.write(f"WARNING: Failed to extract standalone figure for slide {slide_num}: {e}\n")

        composite_fig_path = None
        if len(fig_paths) > 1 and img_dir:
            comp_target = os.path.join(img_dir, f"slide_{slide_num:02d}_composite.png")
            composite_fig_path = create_composite_image(fig_paths, comp_target)

        has_images = bool(len(substantive_images) > 0 or (len(raw_lines) == 0 and len(image_list) > 0))
        
        # Render high-res page image if requested
        img_path = None
        image_extraction_error = False
        if img_dir:
            try:
                pix = page.get_pixmap(dpi=150)
                img_path = os.path.join(img_dir, f"slide_{slide_num:02d}.png")
                pix.save(img_path)
            except Exception as e:
                sys.stderr.write(f"WARNING: Failed to render page image for slide {slide_num}: {e}\n")
                image_extraction_error = True
            
        # Detect tables (PyMuPDF built-in table finder + text heuristics)
        has_tables = False
        has_image_table = False
        raw_tables = []
        try:
            tabs = page.find_tables()
            if tabs and len(tabs.tables) > 0:
                has_tables = True
                if len(raw_lines) > 0:
                    for tab in tabs.tables:
                        extracted = tab.extract() or []
                        cleaned_rows = [
                            [sanitize_presentation_text((c or "").strip().replace("\n", " ")) for c in row]
                            for row in extracted
                        ]
                        if cleaned_rows:
                            raw_tables.append({
                                "headers": cleaned_rows[0],
                                "rows": cleaned_rows[1:],
                            })
        except Exception:
            pass
            
        if not has_tables:
            for l in raw_lines:
                if "\t" in l or " | " in l:
                    has_tables = True
                    break
                    
        total_chars = sum(len(line) for line in raw_lines)
        total_words = sum(len(line.split()) for line in raw_lines)
        has_visual_content = bool(has_images or has_tables)
        has_visuals = has_visual_content
        is_image_heavy = bool(has_visual_content and total_words < 5)
        is_scanned = bool(len(raw_lines) == 0 and has_images)
        
        # Scanned table vs Native vector table:
        # has_image_table is True ONLY if the table is in a scanned page or lacks native text lines
        if has_tables and (len(raw_lines) == 0 or is_scanned):
            has_image_table = True

        # Run targeted OCR evidence extraction if visual content exists OR text is sparse (< 5 words)
        ocr_lines = []
        ocr_conf = 0.0
        ocr_confident = False
        ocr_uncertain = False
        temp_img_created = False
        ocr_img_path = img_path
        if has_visuals or total_words < 5 or len(raw_lines) == 0:
            if not ocr_img_path:
                import tempfile
                pix_tmp = page.get_pixmap(dpi=150)
                tmp_fd, ocr_img_path = tempfile.mkstemp(suffix=f"_slide_{slide_num:02d}.png")
                os.close(tmp_fd)
                pix_tmp.save(ocr_img_path)
                temp_img_created = True

            if ocr_img_path and os.path.exists(ocr_img_path):
                ocr_lines, ocr_conf, ocr_confident, ocr_uncertain = run_ocr_on_image(ocr_img_path)
                if temp_img_created and os.path.exists(ocr_img_path):
                    try:
                        os.remove(ocr_img_path)
                    except Exception:
                        pass

        title = raw_lines[0] if raw_lines else (ocr_lines[0] if ocr_lines else f"Slide {slide_num}")
        # Filter out plain numbers or headers
        if len(raw_lines) > 1 and (len(title) <= 2 or title.isdigit()):
            title = raw_lines[1]
        elif len(raw_lines) == 0 and len(ocr_lines) > 1 and (len(title) <= 2 or title.isdigit()):
            title = ocr_lines[1]

        if not has_image_table and has_images:
            has_image_table = detect_image_table(title, raw_lines, ocr_lines, has_images)
            if has_image_table:
                has_tables = True
                is_image_heavy = False

        has_image_text = bool(ocr_confident and len(ocr_lines) > 0)
        is_pure_visual = bool(len(raw_lines) == 0 and not has_image_text and has_visual_content and not ocr_uncertain and not has_image_table)
        needs_vision = bool(has_visual_content and total_chars < 50) or is_scanned or has_image_text or ocr_uncertain or has_image_table
                
        slides_data.append({
            "slide_number": slide_num,
            "title_raw": title,
            "text_lines": raw_lines,
            "raw_tables": raw_tables,
            "ocr_text_lines": ocr_lines,
            "has_images": has_images,
            "has_standalone_figure": has_standalone_figure,
            "fig_path": composite_fig_path or standalone_fig_path,
            "fig_paths": fig_paths,
            "composite_fig_path": composite_fig_path,
            "has_tables": has_tables,
            "has_image_table": has_image_table,
            "has_image_text": has_image_text,
            "is_image_text_bearing": has_image_text,
            "is_pure_visual": is_pure_visual,
            "is_image_only": (len(raw_lines) == 0 and has_visual_content and not has_image_text and not ocr_uncertain and not has_image_table),
            "is_image_heavy": is_image_heavy,
            "is_scanned": is_scanned,
            "needs_vision_inspection": needs_vision,
            "ocr_confidence": ocr_conf,
            "ocr_uncertain": ocr_uncertain,
            "needs_student_review": ocr_uncertain,
            "student_review_note": "⚠️ بازبینی دانشجو: متن استخراج‌شده با OCR دارای عدم قطعیت آماری یا کیفیت پایین است." if ocr_uncertain else "",
            "ocr_hint": "⚠️ Visual text detected via OCR (diagram/micrograph labels). Agent MUST translate labels." if has_image_text else ("⚠️ Scanned/image page without text layer." if is_scanned else ""),
            "img_path": img_path,
            "image_extraction_error": image_extraction_error
        })
        
    return slides_data

def main():
    parser = argparse.ArgumentParser(description="Universal dual-engine presentation extractor")
    parser.add_argument("--input", "-i", required=True, help="Input PPTX or PDF file")
    parser.add_argument("--output", "-o", default="raw_slides.json", help="Output JSON path")
    parser.add_argument("--img-dir", help="Directory to save extracted slide images")
    args = parser.parse_args()
    
    if not os.path.exists(args.input):
        print(f"Error: Input file '{args.input}' not found!", file=sys.stderr)
        sys.exit(1)
        
    ext = os.path.splitext(args.input)[1].lower()
    if ext == ".pptx":
        print(f"Extracting PPTX presentation: {args.input}")
        data = extract_pptx(args.input, args.img_dir)
    elif ext == ".pdf":
        print(f"Extracting PDF presentation: {args.input}")
        data = extract_pdf(args.input, args.img_dir)
    else:
        print(f"Error: Unsupported file format '{ext}'. Must be .pptx or .pdf", file=sys.stderr)
        sys.exit(1)
        
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        
    print(f"Successfully extracted {len(data)} slides into '{args.output}'.")
    image_only_count = sum(1 for s in data if s.get("is_image_only", False))
    print(f"Total slides: {len(data)} | Image-only slides: {image_only_count}")

if __name__ == "__main__":
    main()
