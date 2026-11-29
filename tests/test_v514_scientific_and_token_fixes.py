import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import text_utils as tu


def test_s01_prune_preserves_clinical_caveats_and_negations_under_matching_lead():
    # 1. Matching lead ("درمان دارویی:") must NOT drop body with clinical caveat/timing
    slide_obj_1 = {
        "slide_number": 1,
        "title_fa": "درمان زخم پپتیک",
        "bullets": [{"lead": "درمان دارویی:", "text": "مهارکننده پمپ پروتون"}],
        "spoken_lecture": "درمان دارویی: مصرف آن نیم ساعت قبل از صبحانه با معده خالی الزامی است و در غیر این صورت اثر آن کاهش می‌یابد.",
    }
    pruned_1 = tu.prune_redundant_slide_reading(slide_obj_1)
    assert "قبل از صبحانه" in pruned_1 or "کاهش" in pruned_1

    # 2. Negation/contraindication ("ممنوع") must NEVER be pruned
    slide_obj_2 = {
        "slide_number": 2,
        "title_fa": "بتابلوکرها",
        "bullets": [{"lead": "اندیکاسیون:", "text": "بتابلوکر در نارسایی قلبی"}],
        "spoken_lecture": "در نارسایی حاد قلبی دکامپانسه تجویز بتابلوکر ممنوع است.",
    }
    pruned_2 = tu.prune_redundant_slide_reading(slide_obj_2)
    assert "ممنوع" in pruned_2

    # 3. No false substring match ("دوز" vs "آسیدوز")
    slide_obj_3 = {
        "slide_number": 3,
        "title_fa": "اختلالات اسید و باز",
        "bullets": [{"lead": "یافته:", "text": "بیمار دچار آسیدوز متابولیک شدید می‌شود"}],
        "spoken_lecture": "در این بیمار تنظیم دوز بسیار حیاتی است.",
    }
    pruned_3 = tu.prune_redundant_slide_reading(slide_obj_3)
    assert "دوز" in pruned_3

    # 4. Dict-format table_data handled properly without crashing or iterating keys
    slide_obj_4 = {
        "slide_number": 4,
        "title_fa": "مقایسه داروها",
        "bullets": [{"lead": "کلیات:", "text": "بررسی جدول"}],
        "table_data": {
            "headers": ["دارو", "مورد مصرف"],
            "rows": [["امپرازول", "رفلاکس معده"]],
        },
        "spoken_lecture": "امپرازول در رفلاکس معده کاربرد دارد. نکته مهم این است که مصرف آن در بارداری نیازمند احتیاط است.",
    }
    pruned_4 = tu.prune_redundant_slide_reading(slide_obj_4)
    assert "بارداری" in pruned_4


def test_s02_inequality_polarity_reversal_and_medical_units():
    import verify_slide_alignment as vsa

    # 1. Medical units, Persian decimal '۶/۵ درصد', and '۱۰.۵ هزار'
    text = "TSH < 0.5 mIU/L, HbA1c ≥ 6.5%, GFR 45 mL/min, Osmolality 290 mOsm/kg, AST 85 U/L, Albumin 3.5 g/dL, Tacrolimus 12 ng/mL, شیوع ۶/۵ درصد و ۱۰.۵ هزار بیمار"
    facts = tu.extract_clinical_facts(text)
    assert "< 0.5" in facts["inequalities"]
    assert ">= 6.5" in facts["inequalities"]
    assert "0.5 miu/l" in facts["lab_values"]
    assert "45 ml/min" in facts["lab_values"]
    assert "290 mosm/kg" in facts["lab_values"]
    assert "85 u/l" in facts["lab_values"]
    assert "3.5 g/dl" in facts["lab_values"]
    assert "12 ng/ml" in facts["lab_values"]
    assert "6.5%" in facts["percentages"]
    assert "10500" in facts["numbers"]

    # 2. INEQUALITY_POLARITY_REVERSAL error when < flipped to >
    raw_slides = [
        {"slide_number": 1, "title": "Thyroid", "text_lines": ["TSH < 0.5 mIU/L indicates hyperthyroidism", "HbA1c ≥ 6.5%"]}
    ]
    trans_slides = [
        {
            "slide_number": 1,
            "title_fa": "تیروئید",
            "bullets": [
                {"lead": "تفسیر:", "text": "مقدار TSH > 0.5 mIU/L نشانه پرکاری تیروئید است و HbA1c ≥ 6.5%"}
            ],
            "spoken_lecture": "",
        }
    ]
    issues = vsa.check_slide_pair(raw_slides[0], trans_slides[0])
    rev_errors = [i for i in issues if i.get("error_type") == "INEQUALITY_POLARITY_REVERSAL"]
    assert len(rev_errors) >= 1
    assert rev_errors[0]["severity"] == "error"


def test_s03_track1_hallucination_precision_and_ungrounded_drug():
    import verify_lecture_alignment as vla

    segments = [
        {
            "segment_id": "seg_1",
            "start_sec": 0,
            "end_sec": 60,
            "text": "بیمار با گاستریت حاد مراجعه کرده و بررسی اندوسکوپی انجام می‌شود.",
            "tokens": tu.extract_tokens("بیمار با گاستریت حاد مراجعه کرده و بررسی اندوسکوپی انجام می‌شود."),
        }
    ]
    # Slide injects ungrounded drug + dosage (وانکومایسین 1000 mg) plus long filler
    filler = " ".join([f"مکانیسم_اضافی_{i}" for i in range(60)])
    slides = [
        {
            "slide_number": 1,
            "title_fa": "گاستریت",
            "audio_time_range": "00:00 - 01:00",
            "bullets": [{"lead": "ارزیابی:", "text": "گاستریت حاد و اندوسکوپی"}],
            "spoken_lecture": f"در گاستریت حاد اندوسکوپی انجام می‌شود. همچنین تجویز وانکومایسین 1000 mg توصیه می‌گردد. {filler}",
        }
    ]
    issues, _stats = vla.evaluate_slide_level_grounding(slides, segments)
    issue_types = {i["type"] for i in issues}
    assert "SLIDE_AUDIO_MISALIGNMENT" in issue_types or "UNGROUNDED_SPOKEN_CLINICAL_FACT" in issue_types
    assert "UNGROUNDED_SPOKEN_CLINICAL_FACT" in issue_types


def test_s04_clinical_multiword_parentheticals_allowed_and_titlecase_blocked():
    allowed_phrases = [
        "Acute pancreatitis",
        "Primary hyperparathyroidism",
        "Benign prostatic hyperplasia",
        "Peptic ulcer disease",
        "Early satiety",
    ]
    for phrase in allowed_phrases:
        assert tu.is_allowed_parenthetical(phrase) is True, f"Expected '{phrase}' to be allowed"
        kept = tu.clean_lecture_parentheses(f"بیماری ({phrase}) است.")
        assert f"({phrase})" in kept

    blocked_phrases = ["Define", "Older age", "Water", "House"]
    for phrase in blocked_phrases:
        assert tu.is_allowed_parenthetical(phrase) is False, f"Expected '{phrase}' to be blocked"


def test_s05_pptx_two_pass_background_filter_and_raw_tables_and_reading_order(tmp_path):
    from io import BytesIO
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches
    import extract_presentation as ep

    prs = Presentation()
    prs.slide_width = Inches(10)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    # Slide 1: Full-slide background at shape index 0 BEFORE 3 text lines
    s1 = prs.slides.add_slide(blank_layout)
    bg_buf = BytesIO()
    Image.new("RGB", (1000, 750), color=(240, 240, 240)).save(bg_buf, format="PNG")
    bg_buf.seek(0)
    s1.shapes.add_picture(bg_buf, Inches(0), Inches(0), width=Inches(10), height=Inches(7.5))
    tb = s1.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(8), Inches(4))
    tf = tb.text_frame
    tf.text = "Slide 1 Title"
    for line in ["Bullet one", "Bullet two", "Bullet three"]:
        p = tf.add_paragraph()
        p.text = line

    # Slide 2: Native table + Speaker Notes
    s2 = prs.slides.add_slide(blank_layout)
    tbl_shape = s2.shapes.add_table(2, 2, Inches(0.5), Inches(1.0), Inches(6), Inches(2))
    tbl = tbl_shape.table
    tbl.cell(0, 0).text = "Drug"
    tbl.cell(0, 1).text = "Dose"
    tbl.cell(1, 0).text = "Omeprazole"
    tbl.cell(1, 1).text = "20 mg"
    s2.notes_slide.notes_text_frame.text = "Reference: Harrison Ch. 317"

    pptx_path = tmp_path / "test_s05.pptx"
    prs.save(str(pptx_path))

    slides = ep.extract_pptx(str(pptx_path))
    assert slides[0]["has_images"] is False, "Full-slide background at index 0 must be filtered out"
    assert len(slides[1]["raw_tables"]) == 1
    assert slides[1]["raw_tables"][0]["headers"] == ["Drug", "Dose"]
    assert slides[1]["raw_tables"][0]["rows"] == [["Omeprazole", "20 mg"]]
    assert "Harrison" in slides[1]["speaker_notes"]
    assert "Harrison" not in " ".join(slides[1]["text_lines"])


def test_s06_roman_numeral_table_and_thousands_comma_and_pharma_synonyms_and_body_fallback(tmp_path):
    import verify_slide_alignment as vsa
    import create_slide_pamphlet as csp
    from docx import Document

    # 1. Roman numerals in table + thousands comma + pharma synonyms (PTU, ASA)
    raw_slide = {
        "slide_number": 1,
        "title_raw": "Thyroid & Anticoagulation",
        "text_lines": [
            "Type I vs Stage IV classification",
            "Prevalence 10,000 cases",
            "Treatment with PTU or ASA",
        ],
        "has_tables": True,
        "ocr_text_lines": [],
    }
    trans_slide = {
        "slide_number": 1,
        "title_fa": "تیروئید و داروهای ضدانعقاد",
        "bullets": [
            {"lead": "شیوع:", "body": "موارد 10000 بیمار"},
            {"lead": "درمان:", "text": "تجویز پروپیل‌تیواوراسیل و آسپرین"},
        ],
        "table_data": {
            "headers": ["دسته", "توضیح"],
            "rows": [["تیپ ۱", "خفیف"], ["استیج ۴", "پیشرفته"]],
        },
        "spoken_lecture": "",
    }
    issues = vsa.check_slide_pair(raw_slide, trans_slide)
    err_types = {i.get("error_type") for i in issues if i.get("severity") == "error"}
    assert "UNGROUNDED_TABLE_ROW_CONTENT" not in err_types
    assert "PARAMETRIC_BULLET_FABRICATION" not in err_types
    assert "UNSUPPORTED_SLIDE_BOX_CONTENT" not in err_types

    # 2. Bullet with 'body' key must render in Word docx
    doc = Document()
    csp.add_slide_box_from_json(doc, {
        "slide_number": 1,
        "title_fa": "تست بالت",
        "bullets": [{"lead": "عنوان", "body": "متن تستی رندر شده"}],
    })
    out_docx = tmp_path / "test_s06.docx"
    doc.save(str(out_docx))
    loaded = Document(str(out_docx))
    all_text = "\n".join(
        p.text for tbl in loaded.tables for row in tbl.rows for cell in row.cells for p in cell.paragraphs
    )
    assert "متن تستی رندر شده" in all_text


def test_s07_stage3_egm_union_and_hard_fail_enforcement(tmp_path):
    import json
    import subprocess
    import verify_lecture_alignment as vla

    # 1. Stage 3 EGM union: chunk covered by total_covered_tokens (slide content) even when spoken_lecture is empty
    chunks = [
        {
            "file": "part01.txt",
            "start_sec": 0,
            "end_sec": 120,
            "duration": 120,
            "tokens": tu.extract_tokens("دیابت شیرین قند خون ناشتا هموگلوبین گلیکوزیله"),
        }
    ]
    total_covered = tu.extract_tokens("دیابت شیرین قند خون ناشتا هموگلوبین گلیکوزیله")
    passed_cov, ratio, uncovered, *_ = vla.evaluate_chunk_coverage_gate(
        chunks, [(0, 120)], total_covered, min_chunk_duration=60, threshold=0.50, return_displaced=True
    )
    assert passed_cov is True
    assert uncovered == []

    # 2. Stage 4 table_data flattening prevents false CLINICAL_FACT_CRITICAL_OMISSION on table-only slides
    seg_txt = "دوز امپرازول 20 mg روزانه و پنتوپرازول 40 mg تجویز می‌شود."
    segments = [
        {
            "segment_id": "seg_1",
            "start_sec": 0,
            "end_sec": 60,
            "text": seg_txt,
            "tokens": tu.extract_tokens(seg_txt),
        }
    ]
    slides = [
        {
            "slide_number": 1,
            "title_fa": "داروهای مهارکننده پمپ پروتون",
            "audio_time_range": "00:00 - 01:00",
            "bullets": [],
            "table_data": {
                "headers": ["دارو", "دوز"],
                "rows": [["امپرازول", "20 mg"], ["پنتوپرازول", "40 mg"]],
            },
            "spoken_lecture": "",
        }
    ]
    issues, _ = vla.evaluate_slide_level_grounding(slides, segments)
    err_types = {i["type"] for i in issues}
    assert "CLINICAL_FACT_CRITICAL_OMISSION" not in err_types
    assert "SLIDE_SPOKEN_LECTURE_EMPTY" not in err_types

    # 3. CRITICAL CLINICAL FACT OMISSION cannot be bypassed with --allow-review (exit code 1)
    t_dir = tmp_path / "transcripts"
    t_dir.mkdir()
    (t_dir / "part01.txt").write_text("[00:00:00 - 00:02:00]\nتجویز متفورمین 500 mg و گلی‌بنکلامید 5 mg و انسولین 10 iu در دیابت.\n", encoding="utf-8")
    slides_json = tmp_path / "translated.json"
    slides_json.write_text(json.dumps([
        {
            "slide_number": 1,
            "title_fa": "دیابت",
            "audio_time_range": "00:00 - 02:00",
            "bullets": [{"lead": "دیابت:", "text": "کنترل قند خون در بیماران دیابتی"}],
            "spoken_lecture": "در بیماران دیابتی کنترل قند خون اهمیت دارد.",
        }
    ], ensure_ascii=False), encoding="utf-8")
    from docx import Document
    docx_path = tmp_path / "dummy.docx"
    d = Document()
    d.add_heading("دیابت [⏱️00:00 - 02:00]", level=1)
    d.add_paragraph("در بیماران دیابتی کنترل قند خون اهمیت دارد.")
    d.save(str(docx_path))

    diag_json = tmp_path / "diag.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "verify_lecture_alignment.py"),
            "--docx", str(docx_path),
            "--translated", str(slides_json),
            "--transcripts-dir", str(t_dir),
            "--diagnostic-json", str(diag_json),
            "--allow-review",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    diag = json.loads(diag_json.read_text(encoding="utf-8"))
    assert diag["gate_status"] == "FAILED_HARD"


def test_s08_opening_khaste_nabashid_not_false_termination():
    slides = []
    for i in range(1, 21):
        spk = "سلام و خسته نباشید به همه دانشجویان عزیز، جلسه را شروع می‌کنیم." if i == 1 else f"توضیحات اسلاید شماره {i} درباره مبحث گوارش."
        slides.append({
            "slide_number": i,
            "audio_time_range": f"{i-1:02d}:00 - {i:02d}:00",
            "spoken_lecture": spk,
        })
    assert tu.detect_lecture_termination_slide(slides) is None

    # Now add actual termination at slide 18 with no advancing audio after it
    slides[17]["spoken_lecture"] = "به پایان جلسه رسیدیم، خسته نباشید و خداحافظ."
    slides[18]["spoken_lecture"] = ""
    slides[18]["audio_time_range"] = ""
    slides[18]["is_skipped"] = True
    slides[19]["spoken_lecture"] = ""
    slides[19]["audio_time_range"] = ""
    slides[19]["is_skipped"] = True
    assert tu.detect_lecture_termination_slide(slides) == 18


def test_s09_latex_preserves_underscores_and_medical_greek(tmp_path):
    from docx import Document
    import create_slide_pamphlet as csp

    assert tu.sanitize_latex_math("HLA_B27") == "HLA_B27"
    assert tu.sanitize_latex_math("Slide_01") == "Slide_01"
    assert tu.sanitize_latex_math(r"NF-\kappa B") == "NF-κ B" or "NF-κ" in tu.sanitize_latex_math(r"NF-\kappa B")
    assert tu.sanitize_latex_math(r"\chi^2") == "χ²"
    assert tu.sanitize_latex_math("$500") == "$500"
    assert tu.sanitize_latex_math("H_2O") == "H₂O"

    # BiDi punctuation spacing: no space before '،' or '.'
    doc = Document()
    p = doc.add_paragraph()
    csp._render_bidi_line(p, "داروی (PPI)، بسیار موثر است.")
    full_line = "".join(r.text for r in p.runs)
    assert "(PPI) ،" not in full_line
    assert "(PPI)،" in full_line


def test_s10_transcribe_chunks_exits_nonzero_on_chunk_failure(tmp_path, monkeypatch):
    import json
    import transcribe_chunks as tc
    import verify_lecture_alignment as vla

    chunk1 = tmp_path / "chunk_01.m4a"
    chunk2 = tmp_path / "chunk_02.m4a"
    chunk1.write_bytes(b"fake_audio_1")
    chunk2.write_bytes(b"fake_audio_2")
    manifest_path = tmp_path / "chunks_manifest.json"
    manifest_path.write_text(json.dumps({
        "chunks": [
            {"path": str(chunk1), "timestamp_start": "00:00:00", "end_sec": 540},
            {"path": str(chunk2), "timestamp_start": "00:09:00", "end_sec": 1080},
        ]
    }), encoding="utf-8")
    out_dir = tmp_path / "transcripts"

    def _fake_transcribe(chunk_path, api_key, model=tc.DEFAULT_PRIMARY_MODEL, **kwargs):
        if "chunk_02" in chunk_path:
            raise RuntimeError("Simulated HTTP 500 chunk failure")
        return "[00:00] متن تست بخش اول."

    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setattr(tc, "transcribe_chunk_with_gemini_rest", _fake_transcribe)
    monkeypatch.setattr(sys, "argv", [
        "transcribe_chunks.py",
        "--manifest", str(manifest_path),
        "--output-dir", str(out_dir),
    ])
    with pytest.raises(SystemExit) as exc_info:
        tc.main()
    assert exc_info.value.code == 1

    # Also verify Mode A inline [MM:SS] parsing in verify_lecture_alignment
    segs = vla.build_transcript_segments([{
        "file": "part02.txt",
        "start_sec": 540,
        "end_sec": 1080,
        "text": "[00:09:00 - 00:18:00] بیانات\n[01:00] توضیح درباره تیروئید.\n[03:00] توضیح درباره آدرنال.",
        "tokens": set(),
    }])
    assert len(segs) == 2
    assert segs[0]["grounding_mode"] == "timestamped"
    assert segs[0]["start_sec"] == 600  # 540 + 60
    assert segs[1]["start_sec"] == 720  # 540 + 180


def test_t02_route_transcripts_to_batches_assigns_relevant_chunks_with_halo(tmp_path):
    import json
    import batch_orchestrator as bo

    t_dir = tmp_path / "transcripts"
    t_dir.mkdir()
    chunks_content = [
        "[00:00:00 - 00:05:00]\nبررسی بیماری‌های تیروئید و هیپوتیروئیدی و TSH سرم.",
        "[00:05:00 - 00:10:00]\nادامه درمان تیروئید با لووتیروکسین و پرکاری تیروئید.",
        "[00:10:00 - 00:15:00]\nمبحث غده آدرنال، سندرم کوشینگ و کورتیزول سرم.",
        "[00:15:00 - 00:20:00]\nادامه آدرنال، فئوکروموسیتوم و آلدسترونیسم اولیه.",
        "[00:20:00 - 00:25:00]\nمبحث پانکراس، پانکراتیت حاد و آمیلاز و لیپاز سرم.",
        "[00:25:00 - 00:30:00]\nعوارض پانکراتیت حاد، کیست کاذب پانکراس و درمان حمایتی.",
    ]
    for idx, txt in enumerate(chunks_content, 1):
        (t_dir / f"part{idx:02d}.txt").write_text(txt, encoding="utf-8")

    raw_slides = [
        {"slide_number": 1, "title_raw": "Thyroid", "text_lines": ["Hypothyroidism and TSH"]},
        {"slide_number": 2, "title_raw": "Levothyroxine", "text_lines": ["Thyroid hormone therapy"]},
        {"slide_number": 3, "title_raw": "Adrenal", "text_lines": ["Cushing syndrome and cortisol"]},
        {"slide_number": 4, "title_raw": "Pheochromocytoma", "text_lines": ["Adrenal medulla and aldosterone"]},
        {"slide_number": 5, "title_raw": "Pancreas", "text_lines": ["Acute pancreatitis, amylase, lipase"]},
        {"slide_number": 6, "title_raw": "Pancreatitis complications", "text_lines": ["Pseudocyst of pancreas"]},
    ]
    raw_path = tmp_path / "raw_slides.json"
    raw_path.write_text(json.dumps(raw_slides), encoding="utf-8")
    batches_dir = tmp_path / "batches"

    manifest = bo.partition_slides(
        raw_slides_path=str(raw_path),
        batches_dir=str(batches_dir),
        batch_size=2,
        halo_size=1,
        transcripts_dir=str(t_dir),
        chunks_manifest_path=str(tmp_path / "missing_manifest.json"),
    )
    assert manifest["total_batches"] == 3
    for b in manifest["batches"]:
        assigned = b["assigned_transcripts"]
        assert 1 <= len(assigned) < 6, f"Batch {b['batch_id']} should not receive all 6 chunks: {assigned}"
        assert all("global_start_sec" in a for a in assigned)
    # Batch 1 (Thyroid) should include part01/part02 and NOT part06
    b1_files = {a["chunk_index"] for a in manifest["batches"][0]["assigned_transcripts"]}
    assert 1 in b1_files and 6 not in b1_files
    # Batch 3 (Pancreas) should include part05/part06 and NOT part01
    b3_files = {a["chunk_index"] for a in manifest["batches"][2]["assigned_transcripts"]}
    assert (5 in b3_files or 6 in b3_files) and 1 not in b3_files


def test_t04_native_extracted_table_does_not_force_vision():
    import batch_orchestrator as bo

    native_table_slide = {
        "slide_number": 5,
        "has_tables": True,
        "has_image_table": False,
        "is_scanned": False,
        "needs_vision_inspection": True,
        "raw_tables": [{"headers": ["Drug", "Dose"], "rows": [["PPI", "20 mg"]]}],
        "img_path": "slide_images/slide_05.png",
    }
    assert bo._slide_needs_vision(native_table_slide) is False

    image_table_slide = {
        "slide_number": 6,
        "has_tables": True,
        "has_image_table": True,
        "img_path": "slide_images/slide_06.png",
    }
    assert bo._slide_needs_vision(image_table_slide) is True


def test_t05_balanced_partitioning_avoids_tiny_tail_batch(tmp_path):
    import json
    import batch_orchestrator as bo

    raw_slides = [
        {"slide_number": i, "title_raw": f"Slide {i}", "text_lines": [f"Line {i}"]}
        for i in range(1, 27)
    ]
    raw_path = tmp_path / "raw_26.json"
    raw_path.write_text(json.dumps(raw_slides), encoding="utf-8")
    batches_dir = tmp_path / "batches"

    manifest = bo.partition_slides(
        raw_slides_path=str(raw_path),
        batches_dir=str(batches_dir),
        batch_size=12,
        halo_size=1,
    )
    assert manifest["total_batches"] == 2
    counts = [b["slide_count"] for b in manifest["batches"]]
    assert counts == [13, 13]

    # Also verify sparse shard defaults in _sanitize_slide_object
    sanitized = bo._sanitize_slide_object({"slide_number": 1, "title_fa": "تست", "bullets": ["بالت ۱"]})
    assert sanitized["spoken_lecture"] == ""
    assert sanitized["ref_note"] == ""
    assert sanitized["qa_list"] == []
    assert sanitized["cross_references"] == []
    assert sanitized["is_ceremonial"] is False
    assert sanitized["is_skipped"] is False


def test_t03_qa_dossier_includes_focused_audit_packets(tmp_path):
    import json
    import batch_orchestrator as bo

    raw_slides = [
        {"slide_number": 1, "title_raw": "Intro", "text_lines": ["Overview of GI"]},
        {"slide_number": 2, "title_raw": "Image Table", "text_lines": [], "has_tables": True, "has_image_table": True, "img_path": "slide_images/slide_02.png"},
        {"slide_number": 3, "title_raw": "Dosing", "text_lines": ["Omeprazole 20 mg daily, TSH < 0.5 mIU/L"]},
        {"slide_number": 4, "title_raw": "Summary", "text_lines": ["Follow up"]},
    ]
    trans_slides = [
        {"slide_number": 1, "title_fa": "مقدمه", "bullets": ["کلیات"], "spoken_lecture": "مقدمه"},
        {"slide_number": 2, "title_fa": "جدول", "bullets": [], "table_data": {"headers": ["A"], "rows": [["1"]]}},
        {"slide_number": 3, "title_fa": "دوز دارو", "bullets": ["امپرازول 20 mg روزانه و TSH < 0.5 mIU/L"]},
        {"slide_number": 4, "title_fa": "جمع‌بندی", "bullets": ["پیگیری"]},
    ]
    raw_path = tmp_path / "raw.json"
    trans_path = tmp_path / "trans.json"
    batches_dir = tmp_path / "batches"
    raw_path.write_text(json.dumps(raw_slides), encoding="utf-8")
    trans_path.write_text(json.dumps(trans_slides), encoding="utf-8")

    # Create manifest with 2 batches to test boundary pairs
    bo.partition_slides(raw_slides_path=str(raw_path), batches_dir=str(batches_dir), batch_size=2)
    res = bo.run_qa_preflight_and_validate(
        raw_slides_path=str(raw_path),
        translated_path=str(trans_path),
        batches_dir=str(batches_dir),
    )
    dossier = json.loads((batches_dir / "qa_target_dossier.json").read_text(encoding="utf-8"))
    packets = dossier["focused_audit_packets"]
    assert any(v["slide_number"] == 2 for v in packets["high_risk_vision_targets"])
    assert any(c["slide_number"] == 3 for c in packets["clinical_fact_audit_slides"])
    assert len(packets["batch_boundary_pairs"]) == 1
    assert packets["batch_boundary_pairs"][0]["pair"] == [2, 3]
    assert len(packets["spot_check_sample"]) >= 1


def test_t07_validate_shard_cli_catches_local_defect(tmp_path):
    import json
    import subprocess

    raw_batch = tmp_path / "batch_01_01_raw.json"
    raw_batch.write_text(json.dumps({
        "batch_id": "batch_01_01",
        "expected_slide_numbers": [1],
        "slides": [
            {"slide_number": 1, "title_raw": "Thyroid", "text_lines": ["TSH < 0.5 mIU/L indicates hyperthyroidism"]}
        ],
    }), encoding="utf-8")

    bad_shard = tmp_path / "bad_shard.json"
    bad_shard.write_text(json.dumps([
        {
            "slide_number": 1,
            "title_fa": "تیروئید",
            "bullets": [{"lead": "تفسیر:", "text": "مقدار TSH > 0.5 mIU/L نشانه پرکاری تیروئید است"}],
        }
    ], ensure_ascii=False), encoding="utf-8")

    proc_bad = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "batch_orchestrator.py"), "validate-shard", "--raw-batch", str(raw_batch), "--shard", str(bad_shard)],
        capture_output=True, text=True,
    )
    assert proc_bad.returncode == 1

    good_shard = tmp_path / "good_shard.json"
    good_shard.write_text(json.dumps([
        {
            "slide_number": 1,
            "title_fa": "تیروئید",
            "bullets": [{"lead": "تفسیر:", "text": "مقدار TSH < 0.5 mIU/L نشانه پرکاری تیروئید است"}],
        }
    ], ensure_ascii=False), encoding="utf-8")

    proc_good = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "batch_orchestrator.py"), "validate-shard", "--raw-batch", str(raw_batch), "--shard", str(good_shard)],
        capture_output=True, text=True,
    )
    assert proc_good.returncode == 0
