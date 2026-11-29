import os
import sys
import pytest

SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts"))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from text_utils import is_ceremonial_slide
from verify_slide_alignment import validate_slide_schema, check_slide_pair
from verify_lecture_alignment import (
    evaluate_word_ratio_gate,
    evaluate_concept_recall_gate,
    evaluate_chunk_coverage_gate,
    check_academic_prose_quality,
    evaluate_slide_level_grounding
)


def test_validate_slide_schema_valid():
    valid_slide = {
        "slide_number": 1,
        "title_fa": "مقدمات غدد",
        "title_en": "Introduction to Endocrinology",
        "bullets": [{"lead": "تعریف", "text": "سیستم هورمونی بدن"}],
        "spoken_lecture": "استاد در این بخش توضیح دادند که سیستم اندوکرین...",
        "ref_note": "بر اساس هاریسون فصل ۳۷۰ تنظیم هورمونی با فیدبک منفی است.",
        "is_ceremonial": False,
        "is_image_heavy": False
    }
    errs = validate_slide_schema(valid_slide, 1)
    assert len(errs) == 0

def test_validate_slide_schema_invalid_types():
    invalid_slide = {
        "slide_number": "not_an_int",
        "title_fa": 12345,  # Should be string
        "bullets": "should be a list",
        "spoken_lecture": 9999,  # Should be string or list
        "is_ceremonial": "yes"  # Should be bool
    }
    errs = validate_slide_schema(invalid_slide, 1)
    assert len(errs) >= 4
    assert any("slide_number" in e for e in errs)
    assert any("title_fa" in e for e in errs)
    assert any("bullets" in e for e in errs)
    assert any("spoken_lecture" in e for e in errs)

def test_evaluate_word_ratio_gate():
    transcript_words = 1000
    lecture_words_passing = 650
    lecture_words_failing = 300
    
    passed_pass, ratio_pass, diag_pass = evaluate_word_ratio_gate(lecture_words_passing, transcript_words, threshold=0.50)
    assert passed_pass is True
    assert ratio_pass == 0.65
    assert diag_pass is None
    
    passed_fail, ratio_fail, diag_fail = evaluate_word_ratio_gate(lecture_words_failing, transcript_words, threshold=0.50)
    assert passed_fail is False
    assert ratio_fail == 0.30
    assert diag_fail is not None
    assert diag_fail["error_type"] == "INSUFFICIENT_LECTURE_COVERAGE"

def test_evaluate_concept_recall_gate():
    chunk_tokens = {"پرولاکتین", "دوپامین", "گیرنده", "d2", "هیپوفیز"}
    
    # Complete coverage (> 60%)
    lecture_tokens_pass = {"پرولاکتین", "دوپامین", "گیرنده", "d2", "آدنوم"}
    passed_pass, recall_pass, missing_pass = evaluate_concept_recall_gate(chunk_tokens, lecture_tokens_pass, threshold=0.60)
    assert passed_pass is True
    assert recall_pass == 4 / 5  # 80%
    assert len(missing_pass) == 0
    
    # Critical omission (< 60%)
    lecture_tokens_fail = {"کلسیم", "تیروئید"}
    passed_fail, recall_fail, missing_fail = evaluate_concept_recall_gate(chunk_tokens, lecture_tokens_fail, threshold=0.60)
    assert passed_fail is False
    assert recall_fail == 0.0
    assert len(missing_fail) == 5

def test_evaluate_chunk_coverage_gate():
    chunks = [
        {"file": "part01.txt", "start_sec": 0, "end_sec": 120, "tokens": {"پرولاکتین", "آدنوم"}},
        {"file": "part02.txt", "start_sec": 120, "end_sec": 240, "tokens": {"تیروئید", "لووتیروکسین"}},
        {"file": "part03.txt", "start_sec": 240, "end_sec": 255, "tokens": {"کوتاه"}},  # <= 30s, ignored
    ]
    # Coverage requires BOTH timestamp AND substantive concept recall >= 50%
    sec_times = [60, 180]  # covers part01 at 60s and part02 at 180s
    lecture_tokens = {"پرولاکتین", "آدنوم", "تیروئید", "لووتیروکسین"}
    
    passed, cov_ratio, uncovered, covered_cnt, eval_cnt = evaluate_chunk_coverage_gate(
        chunks, sec_times, lecture_tokens, min_chunk_duration=30, threshold=0.85
    )
    assert passed is True
    assert cov_ratio == 1.0
    assert len(uncovered) == 0
    assert eval_cnt == 2

def test_ceremonial_slide_detection_and_clinical_safeguards():
    bismillah_slide = {"title_fa": "بسم الله الرحمن الرحیم", "bullets": []}
    salawat_slide = {"title_fa": "اللهم صل علی محمد", "bullets": []}
    thanks_slide = {"title_fa": "با تشکر از توجه شما", "bullets": []}
    academic_slide = {"title_fa": "پاتولوژی آکرومگالی و ترشح GH", "bullets": []}
    
    assert is_ceremonial_slide(bismillah_slide) is True
    assert is_ceremonial_slide(salawat_slide) is True
    assert is_ceremonial_slide(thanks_slide) is True
    assert is_ceremonial_slide(academic_slide) is False

    # Clinical safeguard test: A long clinical slide containing "پایان" or "تقدیم" must NOT be marked ceremonial
    long_clinical_slide = {
        "title_fa": "بررسی سیر بالینی و پایان دوره درمان در بیماران کوشینگ",
        "bullets": [
            {"lead": "پروتکل", "text": "در پایان درمان جراحی، سطح کورتیزول پلاسما در ساعت ۸ صبح پایش می‌شود."},
            {"lead": "تقدیم دارو", "text": "تقدیم هیدروکورتیزون به عنوان درمان جایگزین تا زمان ریکاوری محور هیپوتالاموس-هیپوفیز الزامی است."}
        ]
    }
    assert is_ceremonial_slide(long_clinical_slide) is False

    # Q&A / Any Questions detection test
    qa_slide = {"title_en": "ANY QUESTIONS", "bullets": []}
    assert is_ceremonial_slide(qa_slide) is True

def test_phantom_content_hallucination_detection():
    # Check 3.1: Phantom Content Hallucination Check for Image-Only / Empty Raw Slides
    # If raw slide is image-only with no text, translated slide cannot have fabricated text bullets
    raw_image_only = {"slide_number": 46, "text_lines": [], "is_image_only": True}
    
    # 1. Valid: bullets is empty for image-only slide
    clean_trans = {"slide_number": 46, "bullets": [], "is_image_only": True}
    clean_issues = check_slide_pair(raw_image_only, clean_trans)
    assert not any(e.get("type") == "PHANTOM_CONTENT_HALLUCINATION" for e in clean_issues)
    
    # 2. Hallucinated: raw has zero text, but translated generated fabricated bullets
    hallucinated_trans = {
        "slide_number": 46,
        "bullets": [{"lead": "گام اول", "text": "بررسی بالینی"}],
        "is_ceremonial": False,
        "needs_student_review": False
    }
    hallucinated_issues = check_slide_pair(raw_image_only, hallucinated_trans)
    assert any(e.get("type") == "PHANTOM_CONTENT_HALLUCINATION" for e in hallucinated_issues)
    assert any(e.get("error_type") == "PHANTOM_CONTENT_HALLUCINATION" for e in hallucinated_issues)
    
    # 3. Exemption: Student Review badge explicitly permits manual student notes on image-only slides
    student_review_trans = {
        "slide_number": 46,
        "bullets": [{"lead": "نکته دانشجو", "text": "بررسی جدول توسط دانشجو"}],
        "needs_student_review": True,
        "is_ceremonial": False
    }
    student_issues = check_slide_pair(raw_image_only, student_review_trans)
    assert not any(e.get("type") == "PHANTOM_CONTENT_HALLUCINATION" for e in student_issues)

def test_table_data_schema_and_missing_gate():
    # Valid table_data list format [headers, rows]
    valid_slide = {
        "slide_number": 12,
        "title_fa": "خانواده گیرنده‌ها",
        "title_en": "Hormone Families",
        "bullets": [],
        "has_table": True,
        "table_data": [
            ["گیرنده‌ها", "افکتورها", "مسیرها"],
            [{"cols": ["GPCR", "Gs", "cAMP"]}]
        ]
    }
    errs = validate_slide_schema(valid_slide, 12)
    assert len(errs) == 0

    # Invalid table_data format (must be 2-element list or dict)
    invalid_slide = dict(valid_slide)
    invalid_slide["table_data"] = "not_a_valid_table_structure"
    errs_inv = validate_slide_schema(invalid_slide, 12)
    assert len(errs_inv) > 0

    # Missing table_data warning on table slide
    raw_tbl_slide = {"slide_number": 12, "has_tables": True, "text_lines": ["Table"]}
    trans_no_tbl = {"slide_number": 12, "title_en": "Table", "title_fa": "جدول", "bullets": [], "table_data": None}
    issues = check_slide_pair(raw_tbl_slide, trans_no_tbl)
    assert any(e.get("type") == "MISSING_TABLE_DATA" for e in issues)

def test_check_academic_prose_quality():
    # Colloquial text with broken verbs and fillers
    colloquial_sample = "ببینید این هورمون ترشح می‌شه و سلول‌ها دارن اینو اپروچ می‌کنن و نمی‌شن."
    detected = check_academic_prose_quality(colloquial_sample)
    assert len(detected) >= 3
    assert any("می‌شه" in d for d in detected)
    assert any("ببینید" in d for d in detected)
    assert any("دارن" in d for d in detected)

    # Formal academic medical text
    formal_sample = "این هورمون از سلول‌های اندوکرین ترشح می‌شود و سلول‌های هدف دارای گیرنده‌های اختصاصی به آن پاسخ می‌دهند."
    detected_formal = check_academic_prose_quality(formal_sample)
    assert len(detected_formal) == 0

def test_duplicate_slide_number_detection(tmp_path):
    import json
    import subprocess
    from verify_slide_alignment import main

    raw_data = [
        {"slide_number": 1, "text_lines": ["Slide 1"], "title_raw": "Slide 1"},
        {"slide_number": 1, "text_lines": ["Slide 1 Duplicate"], "title_raw": "Slide 1 Duplicate"},
        {"slide_number": 2, "text_lines": ["Slide 2"], "title_raw": "Slide 2"}
    ]
    trans_data = [
        {"slide_number": 1, "title_fa": "اسلاید ۱", "bullets": []},
        {"slide_number": 2, "title_fa": "اسلاید ۲", "bullets": []}
    ]
    raw_file = tmp_path / "raw_dup.json"
    trans_file = tmp_path / "trans_dup.json"
    diag_file = tmp_path / "diag.json"

    raw_file.write_text(json.dumps(raw_data, ensure_ascii=False), encoding="utf-8")
    trans_file.write_text(json.dumps(trans_data, ensure_ascii=False), encoding="utf-8")

    # Run verify script via subprocess or argument interception
    script_path = os.path.abspath(os.path.join(SCRIPTS_DIR, "verify_slide_alignment.py"))
    res = subprocess.run([
        sys.executable, script_path,
        "--raw", str(raw_file),
        "--translated", str(trans_file),
        "--diagnostic-json", str(diag_file)
    ], capture_output=True, text=True, encoding="utf-8")

    assert res.returncode != 0
    with open(diag_file, "r", encoding="utf-8") as df:
        diag = json.load(df)
    assert any(e.get("error_type") == "DUPLICATE_SLIDE_NUMBER" for e in diag.get("errors", []))

def test_malformed_slide_number_schema_protection(tmp_path):
    import json
    import subprocess

    raw_data = [
        {"slide_number": "slide twelve", "text_lines": ["Slide 12"], "title_raw": "Slide 12"}
    ]
    trans_data = [
        {"slide_number": 1, "title_fa": "اسلاید ۱", "bullets": []}
    ]
    raw_file = tmp_path / "raw_bad.json"
    trans_file = tmp_path / "trans_bad.json"
    diag_file = tmp_path / "diag_bad.json"

    raw_file.write_text(json.dumps(raw_data, ensure_ascii=False), encoding="utf-8")
    trans_file.write_text(json.dumps(trans_data, ensure_ascii=False), encoding="utf-8")

    script_path = os.path.abspath(os.path.join(SCRIPTS_DIR, "verify_slide_alignment.py"))
    res = subprocess.run([
        sys.executable, script_path,
        "--raw", str(raw_file),
        "--translated", str(trans_file),
        "--diagnostic-json", str(diag_file)
    ], capture_output=True, text=True, encoding="utf-8")

    # Script should gracefully exit with error code, NOT crash with unhandled ValueError traceback
    assert "ValueError" not in res.stderr
    with open(diag_file, "r", encoding="utf-8") as df:
        diag = json.load(df)
    assert any(e.get("error_type") == "SCHEMA_VALIDATION_ERROR" for e in diag.get("errors", []))

def test_ref_note_12_word_gate_boundary(tmp_path):
    import json
    import subprocess

    raw_data = [{"slide_number": 1, "text_lines": ["Intro"], "title_raw": "Intro"}]
    
    # 11 words: should fail with SUPERFICIAL_REF_NOTE
    short_words = "یک دو سه چهار پنج شش هفت هشت نه ده یازده"
    trans_short = [{
        "slide_number": 1,
        "title_fa": "مقدمه",
        "bullets": [],
        "is_skipped": True,
        "ref_note": short_words
    }]
    
    raw_file = tmp_path / "raw_ref.json"
    trans_file = tmp_path / "trans_ref.json"
    diag_file = tmp_path / "diag_ref.json"

    raw_file.write_text(json.dumps(raw_data, ensure_ascii=False), encoding="utf-8")
    trans_file.write_text(json.dumps(trans_short, ensure_ascii=False), encoding="utf-8")

    script_path = os.path.abspath(os.path.join(SCRIPTS_DIR, "verify_slide_alignment.py"))
    res = subprocess.run([
        sys.executable, script_path,
        "--raw", str(raw_file),
        "--translated", str(trans_file),
        "--diagnostic-json", str(diag_file)
    ], capture_output=True, text=True, encoding="utf-8")

    assert res.returncode != 0
    with open(diag_file, "r", encoding="utf-8") as df:
        diag = json.load(df)
    assert any(e.get("error_type") == "SUPERFICIAL_REF_NOTE" for e in diag.get("errors", []))

def test_auto_fix_gaps_reads_title_raw(tmp_path):
    import json
    from verify_slide_alignment import auto_fix_gaps

    raw_db = {
        1: {"slide_number": 1, "title_raw": "Real Raw Slide Title", "text_lines": []}
    }
    trans_db = {}
    trans_file = tmp_path / "trans_fix.json"
    trans_file.write_text("[]", encoding="utf-8")

    fixed = auto_fix_gaps(raw_db, trans_db, str(trans_file), 1)
    assert fixed is True
    assert 1 in trans_db
    assert trans_db[1]["title_en"] == "Real Raw Slide Title"

def test_slide_level_grounding_dynamic_threshold():
    from verify_lecture_alignment import evaluate_slide_level_grounding
    
    chunks = [{
        "start_sec": 0,
        "end_sec": 25,
        "text": "هورمون تیرویید ترشح می شود و کلسیم خون تنظیم می شود و گیرنده اثر می کند",
        "tokens": {"هورمون", "تیرویید", "کلسیم", "گیرنده"}
    }]
    
    # Short duration (<30s): threshold is 40%
    # Slide covers 2 out of 4 tokens (50%) -> should pass!
    slides = [{
        "slide_number": 1,
        "audio_time_range": "00:00 - 00:20",
        "spoken_lecture": "در این اسلاید هورمون و تیرویید بررسی می شوند."
    }]
    
    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    assert stats["passed_slides"] == 1
    assert stats["failed_slides"] == 0

def test_slide_level_grounding_monotonicity():
    from verify_lecture_alignment import evaluate_slide_level_grounding
    
    chunks = [
        {"start_sec": 0, "end_sec": 300, "text": "مبحث اول غدد", "tokens": {"مبحث", "اول", "غدد"}},
        {"start_sec": 300, "end_sec": 600, "text": "مبحث دوم غدد", "tokens": {"مبحث", "دوم", "غدد"}}
    ]
    
    # Slide 2 starts at 01:00 (60s) while Slide 1 ended at 03:00 (180s) without cross-ref -> warning
    slides_regression = [
        {"slide_number": 1, "audio_time_range": "00:00 - 03:00", "spoken_lecture": "مبحث اول غدد"},
        {"slide_number": 2, "audio_time_range": "01:00 - 02:00", "spoken_lecture": "مبحث دوم غدد"}
    ]
    issues, stats = evaluate_slide_level_grounding(slides_regression, chunks)
    assert any(i.get("type") == "TEMPORAL_MONOTONICITY_REGRESSION" for i in issues)
    
    # With explicit structural cross-reference, regression is permitted without warning
    slides_cross_ref = [
        {"slide_number": 1, "audio_time_range": "00:00 - 03:00", "spoken_lecture": "مبحث اول غدد"},
        {"slide_number": 2, "audio_time_range": "01:00 - 02:00", "spoken_lecture": "مبحث دوم غدد", "cross_references": [{"target_slide": 1, "reason": "مرور مبحث اسلاید قبل"}]}
    ]
    issues_cr, stats_cr = evaluate_slide_level_grounding(slides_cross_ref, chunks)
    assert not any(i.get("type") == "TEMPORAL_MONOTONICITY_REGRESSION" for i in issues_cr)

def test_multi_slide_multi_topic_segment_grounding():
    """
    Validates that fine-grained segment grounding discriminates between different topics
    within the same 9-minute audio chunk, catching temporally displaced/misaligned slides.
    """
    # 9-minute chunk with 3 distinct semantic sections
    chunk_text = (
        "### ۱. فیزیولوژی غده تیروئید\n"
        "هورمون تیروئید و تیروکسین و گواتر و هاشیموتو و پرکاری تیروئید بررسی شد.\n\n"
        "### ۲. فیزیولوژی غده آدرنال\n"
        "قشر آدرنال و کورتیزول و سندرم کوشینگ و آلدوسترون ترشح می شوند.\n\n"
        "### ۳. فیزیولوژی پانکراس و انسولین\n"
        "سلول های بتا و انسولین و دیابت و گلوکاگون قند خون را تنظیم می کنند.\n"
    )
    
    chunks = [{
        "start_sec": 0,
        "end_sec": 540,
        "text": chunk_text,
        "tokens": {"تیروئید", "تیروکسین", "گواتر", "هاشیموتو", "آدرنال", "کورتیزول", "کوشینگ", "آلدوسترون", "انسولین", "دیابت", "گلوکاگون"}
    }]
    
    # Correctly aligned slides:
    # Slide 1 (00:00 - 02:30) matches Thyroid
    # Slide 2 (03:00 - 05:30) matches Adrenal
    # Slide 3 (06:00 - 08:30) matches Pancreas
    correct_slides = [
        {"slide_number": 1, "audio_time_range": "00:00 - 02:30", "spoken_lecture": "در این اسلاید هورمون تیروئید و گواتر و هاشیموتو و تیروکسین تدریس شد."},
        {"slide_number": 2, "audio_time_range": "03:00 - 05:30", "spoken_lecture": "استاد در این بخش غده آدرنال و کورتیزول و سندرم کوشینگ و آلدوسترون را بررسی فرمودند."},
        {"slide_number": 3, "audio_time_range": "06:00 - 08:30", "spoken_lecture": "در نهایت انسولین و دیابت و گلوکاگون و سلول های بتا در پانکراس تدریس گردید."}
    ]
    
    issues_ok, stats_ok = evaluate_slide_level_grounding(correct_slides, chunks)
    assert stats_ok["failed_slides"] == 0
    assert stats_ok["passed_slides"] == 3
    assert stats_ok["avg_precision"] > 0.20
    
    # Misaligned slide: Slide 1 (at 00:00 - 02:30) talks about Pancreas/Insulin (spoken at 06:00+)
    misaligned_slides = [
        {"slide_number": 1, "audio_time_range": "00:00 - 02:30", "spoken_lecture": "در این اسلاید انسولین و دیابت و گلوکاگون در پانکراس تدریس گردید."},
        {"slide_number": 2, "audio_time_range": "03:00 - 05:30", "spoken_lecture": "استاد در این بخش غده آدرنال و کورتیزول و کوشینگ را بررسی فرمودند."},
        {"slide_number": 3, "audio_time_range": "06:00 - 08:30", "spoken_lecture": "در نهایت هورمون تیروئید و گواتر و هاشیموتو تدریس شد."}
    ]
    
    issues_bad, stats_bad = evaluate_slide_level_grounding(misaligned_slides, chunks)
    assert stats_bad["failed_slides"] >= 1
    assert any(i.get("slide_number") == 1 and i.get("type") == "SLIDE_AUDIO_MISALIGNMENT" for i in issues_bad)

def test_disjoint_audio_segments_evaluation():
    """
    Validates that non-contiguous audio_segments intervals (e.g. 01:00-01:40 and 05:00-06:00)
    are evaluated independently without merging the unrelated intermediate audio.
    """
    chunks = [{
        "start_sec": 0,
        "end_sec": 400,
        "text": (
            "### ۱. مبحث اول\nتیروئید و گواتر و هاشیموتو در اینجا مطرح شد.\n\n"
            "### ۲. مبحث میانی نامرتبط\nاستخوان و کلسیم و پاراتورمون در این فاصله تدریس شد.\n\n"
            "### ۳. بازگشت به مبحث اول\nدر ادامه دوباره تیروئید و پرکاری و تیروتوکسیکوز تدریس شد.\n"
        )
    }]
    
    # Slide with disjoint segments: [60s, 100s] and [300s, 360s]
    # It deliberately omits the middle 108s-248s segment (Bone/Calcium)
    slide_disjoint = [{
        "slide_number": 5,
        "audio_segments": [
            {"start": 60, "end": 100},
            {"start": 300, "end": 360}
        ],
        "spoken_lecture": "استاد در بخش اول و بخش پایانی به بیماری های تیروئید و گواتر و هاشیموتو و پرکاری و تیروتوکسیکوز پرداختند."
    }]
    
    issues, stats = evaluate_slide_level_grounding(slide_disjoint, chunks)
    assert stats["passed_slides"] == 1
    assert stats["failed_slides"] == 0


def test_unanchored_academic_slide_fails_grounding():
    """
    Validates that an academic slide lacking audio timing anchor (no audio_time_range and no audio_segments)
    fails with NO_AUDIO_ANCHOR error instead of being silently skipped.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding
    
    chunks = [{"start_sec": 0, "end_sec": 100, "text": "تست هورمون و ترشح"}]
    slides = [
        {"slide_number": 1, "audio_time_range": "00:00 - 01:00", "spoken_lecture": "تست هورمون و ترشح"},
        {"slide_number": 2, "spoken_lecture": "اسلاید بدون لنگر زمانی"}  # No timing!
    ]
    
    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    assert stats["failed_slides"] >= 1
    assert any(i.get("type") == "NO_AUDIO_ANCHOR" and i.get("slide_number") == 2 for i in issues)

def test_structural_cross_reference_validation():
    """
    Validates dual structural cross-reference parsing:
    Rejects bare emojis and non-existent slide targets, accepts valid objects and textual references.
    """
    from text_utils import validate_cross_reference
    
    available = {1, 2, 3, 5, 12}
    
    # 1. Bare emoji or string rejection
    ok, err = validate_cross_reference("🔗", 12, available)
    assert ok is False
    assert "Cross-references must be structured dictionaries" in err
    
    # 2. Structural object with valid target
    ok, err = validate_cross_reference({"target_slide": 5, "reason": "review of thyroid axis"}, 12, available)
    assert ok is True
    assert err == ""
    
    # 3. Structural object with non-existent target
    ok, err = validate_cross_reference({"target_slide": 99, "reason": "invalid target"}, 12, available)
    assert ok is False
    assert "does not exist" in err
    
    # 4. Textual explicit reference is rejected (Option 1: strict structured dictionaries)
    ok, err = validate_cross_reference("اسلاید ۱۲", 15, available)
    assert ok is False
    assert "Cross-references must be structured dictionaries" in err

def test_four_segment_granularity_within_single_chunk():
    """
    Validates fine-grained segment discrimination across 4 sub-sections inside a single 9-minute chunk.
    Confirms that Slide 2 (mapped to Segment B at 02:00-04:00) ONLY matches Segment B concepts,
    and fails if populated with Segment D concepts.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding
    
    chunk_text = (
        "### ۱. فیزیولوژی غده تیروئید\n"
        "هورمون تیروئید و تیروکسین و گواتر و هاشیموتو در این بخش اول تدریس شد.\n\n"
        "### ۲. بیولوژی غده آدرنال\n"
        "غده آدرنال و ترشح کورتیزول و ایجاد سندرم کوشینگ و آلدوسترون در این بخش دوم تدریس شد.\n\n"
        "### ۳. هموستاز کلسیم و پاراتیروئید\n"
        "غدد پاراتیروئید و ترشح PTH و تنظیم کلسیم سرم و سلامت استخوان در این بخش سوم بررسی گردید.\n\n"
        "### ۴. متابولیسم قند و جزایر لانگرهانس\n"
        "سلول‌های بتای پانکراس و سنتز انسولین و گلوکاگون و بیماری دیابت در بخش چهارم پایان یافت.\n"
    )
    chunks = [{
        "file": "chunk_01.txt",
        "start_sec": 0,
        "end_sec": 540,
        "text": chunk_text
    }]
    
    # 1. Slide correctly mapped to Segment B (02:15 - 03:45)
    slide_b_correct = [{
        "slide_number": 2,
        "audio_time_range": "02:15 - 03:45",
        "spoken_lecture": "استاد به بررسی ترشح کورتیزول از قشر غده آدرنال و عوارض سندرم کوشینگ و آلدوسترون پرداختند."
    }]
    issues_ok, stats_ok = evaluate_slide_level_grounding(slide_b_correct, chunks)
    assert stats_ok["passed_slides"] == 1
    assert stats_ok["failed_slides"] == 0
    assert stats_ok["avg_recall_rate"] > 0.40
    
    # 2. Slide incorrectly populated with Segment D (Pancreas/Insulin/Diabetes) concepts at Segment B's timing
    slide_b_displaced = [{
        "slide_number": 2,
        "audio_time_range": "02:15 - 03:45",
        "spoken_lecture": "استاد به سنتز انسولین از سلول های بتای پانکراس و ترشح گلوکاگون در بیماری دیابت پرداختند."
    }]
    issues_fail, stats_fail = evaluate_slide_level_grounding(slide_b_displaced, chunks)
    assert stats_fail["failed_slides"] == 1
    assert any(i.get("type") == "SLIDE_AUDIO_MISALIGNMENT" and i.get("slide_number") == 2 for i in issues_fail)

def test_large_slide_with_insufficient_recall_fails_grounding():
    """Verifies that large slides with low recall fail grounding even if 3 tokens overlap (closing min_overlap loophole)."""
    chunks = [{
        "file": "part01.txt",
        "start_sec": 0,
        "end_sec": 300,
        "text": ("تولید کورتیزول آلدوسترون آندروژن تستوسترون استروژن کاتکول‌آمین‌ها دوپامین اپی‌نفرین نوراپی‌نفرین "
                 "فئوکروموسیتوم آدنوما کارسینوما هیپرپلازی هیپوکالمی هیپرتانسیون رنین آنژیوتانسین کلرید سدیم منیزیم کلسیم فسفات.")
    }]
    # Slide contains only 3 matched words, but audio window has ~25 substantive medical concepts
    slide = [{
        "slide_number": 1,
        "audio_time_range": "00:00 - 04:00",
        "spoken_lecture": "استاد به موضوع کورتیزول آلدوسترون آندروژن اشاره مختصری کردند بدون هیچ توضیح دیگری."
    }]
    issues, stats = evaluate_slide_level_grounding(slide, chunks)
    # Recall will be ~3/25 = 12%, which is well below the 55% threshold for a 240s slide
    assert stats["failed_slides"] == 1
    assert any(i.get("type") == "SLIDE_AUDIO_MISALIGNMENT" for i in issues)

def test_temporal_regression_severity_thresholds():
    """Verifies that regression > 60s without cross-ref triggers error, while 15-60s triggers warning."""
    chunks = [{
        "file": "part01.txt",
        "start_sec": 0,
        "end_sec": 600,
        "text": "مبحث اول غده آدرنال و سنتز هورمون ها و سپس تیروئید و سپس پانکراس."
    }]
    # Slide 1: 00:00 - 03:00 (180s)
    # Slide 2: 01:30 - 03:00 (regression of 90 seconds > 60s without cross_ref -> ERROR)
    slides_critical = [
        {"slide_number": 1, "audio_time_range": "00:00 - 03:00", "spoken_lecture": "غده آدرنال و سنتز هورمون ها"},
        {"slide_number": 2, "audio_time_range": "01:30 - 03:30", "spoken_lecture": "بازگشت به آدرنال و هورمون ها"}
    ]
    issues_crit, _ = evaluate_slide_level_grounding(slides_critical, chunks)
    crit_issues = [i for i in issues_crit if i.get("type") == "TEMPORAL_MONOTONICITY_REGRESSION"]
    assert len(crit_issues) == 1
    assert crit_issues[0]["severity"] == "error"

    # Slide 3: regression of 30 seconds (15-60s -> WARNING)
    slides_moderate = [
        {"slide_number": 1, "audio_time_range": "00:00 - 03:00", "spoken_lecture": "غده آدرنال و سنتز هورمون ها"},
        {"slide_number": 2, "audio_time_range": "02:30 - 04:00", "spoken_lecture": "غده آدرنال و سنتز هورمون ها"}
    ]
    issues_mod, _ = evaluate_slide_level_grounding(slides_moderate, chunks)
    mod_issues = [i for i in issues_mod if i.get("type") == "TEMPORAL_MONOTONICITY_REGRESSION"]
    assert len(mod_issues) == 1
    assert mod_issues[0]["severity"] == "warning"

def test_clinical_fact_extraction_and_omission_audit():
    """Verifies extraction of dosages, percentages, BP, ranges, and omission warning generation."""
    from text_utils import extract_clinical_facts, compare_clinical_facts

    audio_text = "دوز هیدروکورتیزون 25 mg و پردنیزولون 5 mg است و فشار خون 120/80 mmHg بود و 7% افراد مبتلا بودند."
    lecture_text = "استاد درباره هیدروکورتیزون و پردنیزولون صحبت کردند و فرمودند فشار خون 120/80 mmHg بود."

    aud_facts = extract_clinical_facts(audio_text)
    assert "25 mg" in aud_facts["dosages"]
    assert "5 mg" in aud_facts["dosages"]
    assert "120/80 mmhg" in aud_facts["lab_values"]
    assert "7%" in aud_facts["percentages"]

    lec_facts = extract_clinical_facts(lecture_text)
    comp = compare_clinical_facts(aud_facts, lec_facts)
    assert comp["total_audio_facts"] >= 4
    # 25 mg, 5 mg, and 7% are missing from lecture_text
    assert any("25 mg" in item for item in comp["omissions"])
    assert any("7%" in item for item in comp["omissions"])

def test_provenance_mode_and_confidence_reporting():
    """Verifies that diagnostic metadata accurately reports exact vs estimated confidence."""
    # Mode B (heuristic chunk text)
    chunks_mode_b = [{
        "file": "part01.txt",
        "start_sec": 0,
        "end_sec": 100,
        "text": "تست هورمون رشد و فاکتور رشد شبه انسولین."
    }]
    slides_b = [{"slide_number": 1, "audio_time_range": "00:00 - 01:00", "spoken_lecture": "تست هورمون رشد و فاکتور رشد شبه انسولین."}]
    _, stats_b = evaluate_slide_level_grounding(slides_b, chunks_mode_b)
    assert stats_b["grounding_mode"] == "heuristic"
    assert stats_b["temporal_confidence"] == "estimated"

    # Mode A (exact timestamped segments)
    chunks_mode_a = [{
        "file": "part01.txt",
        "start_sec": 0,
        "end_sec": 100,
        "segments": [
            {"start": 0.0, "end": 60.0, "text": "تست هورمون رشد و فاکتور رشد شبه انسولین."}
        ]
    }]
    _, stats_a = evaluate_slide_level_grounding(slides_b, chunks_mode_a)
    assert stats_a["grounding_mode"] == "timestamped"
    assert stats_a["temporal_confidence"] == "exact"

def test_packager_empty_source_raises_runtime_error(tmp_path):
    """Verifies that package_skill raises RuntimeError if packaging source is empty."""
    from package_skill import build_posix_zip
    empty_dir = tmp_path / "empty_skill"
    empty_dir.mkdir()
    out_zip = tmp_path / "empty.zip"

    with pytest.raises(RuntimeError, match="empty or invalid"):
        build_posix_zip(str(empty_dir), str(out_zip))

def test_timestamped_slide_without_matching_audio_segment_fails():
    """
    Problem 1 Fix: Verifies that a voiced slide claiming an audio timeframe
    where no transcript segments exist fails with SLIDE_AUDIO_NO_TEMPORAL_EVIDENCE (NOT a False PASS).
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [
        {"start_sec": 0, "end_sec": 300, "text": "مبحث اول غدد هیپوفیز", "tokens": {"مبحث", "اول", "غدد", "هیپوفیز"}}
    ]
    # Slide 5 claims audio at 10:00 - 11:00 (600s - 660s), well past available transcript (300s)
    slides = [
        {"slide_number": 5, "audio_time_range": "10:00 - 11:00", "spoken_lecture": "مبحث تومورهای هیپوفیز و پرولاکتینوما"}
    ]
    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    assert stats["failed_slides"] == 1
    assert stats["passed_slides"] == 0
    assert any(i.get("type") == "SLIDE_AUDIO_NO_TEMPORAL_EVIDENCE" and i.get("slide_number") == 5 for i in issues)

def test_chunk_relative_timestamp_conversion():
    """
    Problem 2 Fix: Verifies that build_transcript_segments offsets local chunk-relative Whisper segment timestamps.
    """
    from verify_lecture_alignment import build_transcript_segments

    # Chunk starting at 540s with Whisper segments local to the chunk (0..30s)
    chunks = [{
        "file": "part02.txt",
        "start_sec": 540.0,
        "end_sec": 1080.0,
        "segments": [
            {"start": 10.0, "end": 25.0, "text": "هورمون رشد ترشح می شود"}
        ]
    }]
    segments = build_transcript_segments(chunks)
    assert len(segments) == 1
    # Global seconds should be 540 + 10 = 550 and 540 + 25 = 565
    assert segments[0]["start_sec"] == 550.0
    assert segments[0]["end_sec"] == 565.0
    assert segments[0]["grounding_mode"] == "timestamped"

def test_mixed_provenance_confidence():
    """
    Problem 3 Fix: Verifies that stats reports 'mixed' when both Mode A and Mode B segments are present.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [
        {"file": "part01.txt", "start_sec": 0, "end_sec": 300, "segments": [{"start": 0, "end": 100, "text": "تیروئید و تیروکسین"}]},
        {"file": "part02.txt", "start_sec": 300, "end_sec": 600, "text": "آدرنال و کورتیزول"}
    ]
    slides = [
        {"slide_number": 1, "audio_time_range": "00:00 - 01:00", "spoken_lecture": "تیروئید و تیروکسین"},
        {"slide_number": 2, "audio_time_range": "05:00 - 06:00", "spoken_lecture": "آدرنال و کورتیزول"}
    ]
    _, stats = evaluate_slide_level_grounding(slides, chunks)
    assert stats["grounding_mode"] == "mixed"
    assert stats["temporal_confidence"] == "mixed"
    assert stats["timestamped_segments_count"] >= 1
    assert stats["heuristic_segments_count"] >= 1

def test_strict_audio_segments_schema_validation():
    """
    Problem 4 Fix: Verifies that validate_slide_schema strictly rejects malformed audio_segments.
    """
    from verify_slide_alignment import validate_slide_schema

    # Non-numeric start
    slide_bad_start = {"slide_number": 1, "title_fa": "تست", "bullets": [], "audio_segments": [{"start": "ten", "end": 20}]}
    errs = validate_slide_schema(slide_bad_start, 1)
    assert any("must be numeric" in e for e in errs)

    # Negative start
    slide_neg = {"slide_number": 1, "title_fa": "تست", "bullets": [], "audio_segments": [{"start": -5, "end": 20}]}
    errs = validate_slide_schema(slide_neg, 1)
    assert any("cannot be negative" in e for e in errs)

    # End < start
    slide_rev = {"slide_number": 1, "title_fa": "تست", "bullets": [], "audio_segments": [{"start": 30, "end": 10}]}
    errs = validate_slide_schema(slide_rev, 1)
    assert any("cannot be less than 'start'" in e for e in errs)

    # Overlapping segments
    slide_overlap = {"slide_number": 1, "title_fa": "تست", "bullets": [], "audio_segments": [{"start": 10, "end": 30}, {"start": 25, "end": 40}]}
    errs = validate_slide_schema(slide_overlap, 1)
    assert any("overlaps with previous" in e for e in errs)

    # Valid segments
    slide_valid = {"slide_number": 1, "title_fa": "تست", "bullets": [], "audio_segments": [{"start": 10, "end": 30}, {"start": 35, "end": 50}]}
    errs = validate_slide_schema(slide_valid, 1)
    assert errs == []

def test_invalid_clock_ranges_rejected():
    """
    Problem 5 Fix: Verifies that parse_time_to_seconds and extract_timestamps reject minutes/seconds >= 60.
    """
    from text_utils import parse_time_to_seconds, extract_timestamps

    assert parse_time_to_seconds("12:99") is None
    assert parse_time_to_seconds("99:99") is None
    assert parse_time_to_seconds("25:00:00") is None
    assert parse_time_to_seconds("09:20") == 560
    assert parse_time_to_seconds("01:10:05") == 4205

    # In extract_timestamps, 12:99 is skipped
    ts = extract_timestamps("09:20 الی 12:99 و سپس 15:30")
    assert 560 in ts
    assert 930 in ts
    assert len(ts) == 2

def test_critical_fact_omission_triggers_error():
    """
    Problem 6 Fix: Verifies that omitting dosages or vital lab values triggers hard ERROR,
    while percentages remain WARNING.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [{
        "start_sec": 0,
        "end_sec": 120,
        "text": "درمان با هیدروکورتیزون 25 mg شروع شد و فشار خون 120/80 mmHg بود و 7% عود داشت."
    }]
    # Spoken lecture omits 25 mg and 120/80 mmHg (critical) and 7% (advisory)
    slides = [{
        "slide_number": 1,
        "audio_time_range": "00:00 - 01:30",
        "spoken_lecture": "استاد درباره درمان با هیدروکورتیزون و وضعیت فشار خون و عود بیماری صحبت کردند."
    }]
    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    assert stats["slides_with_fact_omissions"] == 1
    # Critical omission must have severity == "error"
    crit_issues = [i for i in issues if i.get("type") == "CLINICAL_FACT_CRITICAL_OMISSION"]
    assert len(crit_issues) >= 1
    assert crit_issues[0]["severity"] == "error"
    assert any("25 mg" in item for item in crit_issues[0]["critical_omissions"])

def test_version_consistency_verification(tmp_path):
    """
    Verifies that package_skill detects and prevents version mismatch between plugin.json, pyproject.toml, and version.py.
    """
    from package_skill import verify_version_consistency

    # Setup matching files
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "version.py").write_text('__version__ = "4.6.0"\n', encoding="utf-8")
    (tmp_path / "plugin.json").write_text('{"name": "test", "version": "4.6.0"}', encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "test"\nversion = "4.6.0"\n', encoding="utf-8")

    # Should pass without error
    verify_version_consistency(str(tmp_path))

    # Mismatch in plugin.json should raise RuntimeError
    (tmp_path / "plugin.json").write_text('{"name": "test", "version": "4.5.0"}', encoding="utf-8")
    with pytest.raises(RuntimeError, match="Version mismatch in plugin.json"):
        verify_version_consistency(str(tmp_path))

def test_boundary_fallback_tolerance_advisory():
    """
    Problem 10 Fix: Verifies that when a slide matches purely through ±15s boundary tolerance,
    a GROUNDING_BOUNDARY_TOLERANCE_ADVISORY warning is recorded.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    # Segment ends at 100s
    chunks = [{
        "start_sec": 0,
        "end_sec": 100,
        "text": "مبحث هورمون تیروئید و گواتر"
    }]
    # Slide begins at 105s (within 15s boundary of segment end 100s)
    slides = [{
        "slide_number": 1,
        "audio_time_range": "01:45 - 02:30",  # 105s - 150s
        "spoken_lecture": "مبحث هورمون تیروئید و گواتر در اینجا مطرح شد."
    }]
    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    boundary_warns = [i for i in issues if i.get("type") == "GROUNDING_BOUNDARY_TOLERANCE_ADVISORY"]
    assert len(boundary_warns) == 1
    assert boundary_warns[0]["severity"] == "review_required"
    assert stats.get("boundary_fallback_slides") == 1

def test_malformed_mode_a_transcript_segments_sanitized():
    """
    Problem 11 Fix: Verifies that build_transcript_segments sanitizes negative start times
    and inverted intervals (end <= start).
    """
    from verify_lecture_alignment import build_transcript_segments

    chunks = [{
        "start_sec": 0,
        "end_sec": 300,
        "segments": [
            {"start": -5.0, "end": 20.0, "text": "bad start"},
            {"start": 50.0, "end": 30.0, "text": "end less than start"},
            {"start": 10.0, "end": 25.0, "text": "valid segment"}
        ]
    }]
    segs = build_transcript_segments(chunks)
    assert len(segs) == 1
    assert segs[0]["start_sec"] == 10.0
    assert segs[0]["text"] == "valid segment"

def test_strict_drift_chunk_coverage_conditions():
    """
    Direct unit tests for evaluate_chunk_coverage_gate under strict grounding rules:
    - Low recall is NEVER covered (even with matching timestamp).
    - Displaced chunks are NOT covered by default (require allow_review=True).
    - Strict mode rejects displaced chunks even under review.
    """
    from verify_lecture_alignment import evaluate_chunk_coverage_gate

    chunks = [
        {"file": "chunk01.txt", "start_sec": 0, "end_sec": 120, "tokens": {"پرولاکتین", "آدنوم", "دوپامین", "بروموکریپتین"}}
    ]

    # Scenario A: Correct timestamp, but LOW recall (0% recall)
    sec_times_match = [30]  # matches chunk interval
    no_tokens = {"تیروئید", "لووتیروکسین"}
    
    # By default (strict=False, allow_review=False): FAILS because concept recall is 0%
    pass_non_strict, cov_non_strict, uncov_non_strict, _, _ = evaluate_chunk_coverage_gate(
        chunks, sec_times_match, no_tokens, strict=False
    )
    assert pass_non_strict is False
    assert cov_non_strict == 0.0
    assert "chunk01.txt" in uncov_non_strict

    # Under strict=True: FAILS
    pass_strict, cov_strict, uncov_strict, _, _ = evaluate_chunk_coverage_gate(
        chunks, sec_times_match, no_tokens, strict=True
    )
    assert pass_strict is False
    assert cov_strict == 0.0
    assert "chunk01.txt" in uncov_strict

    # Scenario B: Displaced timestamp (drift > 60s), but HIGH recall (100% recall)
    sec_times_drifted = [500]  # 500s is far beyond [0 - 120]
    high_tokens = {"پرولاکتین", "آدنوم", "دوپامین", "بروموکریپتین"}

    # By default (allow_review=False): Displaced chunk does NOT count as covered!
    pass_def, cov_def, uncov_def, _, _, disp_def = evaluate_chunk_coverage_gate(
        chunks, sec_times_drifted, high_tokens, strict=False, allow_review=False, return_displaced=True
    )
    assert pass_def is False
    assert cov_def == 0.0
    assert "chunk01.txt" in disp_def
    assert "chunk01.txt" in uncov_def

    # With allow_review=True: Provisionally covered under human review
    pass_rev, cov_rev, uncov_rev, _, _, disp_rev = evaluate_chunk_coverage_gate(
        chunks, sec_times_drifted, high_tokens, strict=False, allow_review=True, return_displaced=True
    )
    assert pass_rev is True
    assert cov_rev == 1.0
    assert "chunk01.txt" in disp_rev

    # Under strict=True: FAILS even if allow_review=True
    pass_strict_b, cov_strict_b, uncov_strict_b, _, _ = evaluate_chunk_coverage_gate(
        chunks, sec_times_drifted, high_tokens, strict=True, allow_review=True
    )
    assert pass_strict_b is False
    assert "chunk01.txt" in uncov_strict_b

def test_direct_vs_boundary_evidence_separation():
    """
    Verifies that evaluate_slide_level_grounding cleanly separates direct evidence
    from boundary fallback evidence in stats and scores.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [
        {"start_sec": 0, "end_sec": 60, "text": "مبحث هورمون پرولاکتین و دوپامین"},
        {"start_sec": 60, "end_sec": 120, "text": "مبحث تیروئید و گواتر"}
    ]
    slides = [
        # Slide 1: Direct overlap with chunk 1 ([10s - 40s] directly overlaps [0s - 60s])
        {
            "slide_number": 1,
            "audio_time_range": "00:10 - 00:40",
            "spoken_lecture": "هورمون پرولاکتین تحت مهار دوپامین است."
        },
        # Slide 2: Boundary fallback with chunk 2 (Slide starts at 130s, chunk ends at 120s, within 15s boundary)
        {
            "slide_number": 2,
            "audio_time_range": "02:10 - 02:40",  # 130s - 160s
            "spoken_lecture": "تیروئید و گواتر بررسی شد."
        }
    ]

    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    assert stats["voiced_slides"] == 2
    assert stats["direct_grounded_slides"] == 1
    assert stats["boundary_fallback_slides"] == 1
    assert stats["avg_direct_precision"] > 0.0
    assert stats["avg_direct_recall_rate"] > 0.0
    assert stats["avg_boundary_precision"] > 0.0
    assert stats["avg_boundary_recall_rate"] > 0.0

def test_tuple_list_bullet_validation_and_defensive_unpack(tmp_path):
    """
    Issue 2: Verify bullet tuple/list schema validation (must have length 2)
    and defensive unpacking in document generation.
    """
    from verify_slide_alignment import validate_slide_schema
    from create_slide_pamphlet import build_pamphlet_from_json

    # 1. Schema rejects 1-element or 3-element bullet tuples/lists
    bad_slide_1 = {"slide_number": 1, "bullets": [["OnlyLead"]]}
    errs_1 = validate_slide_schema(bad_slide_1, 1)
    assert any("must have exactly 2 elements" in e for e in errs_1)

    bad_slide_3 = {"slide_number": 1, "bullets": [["Lead", "Text", "ExtraElement"]]}
    errs_3 = validate_slide_schema(bad_slide_3, 1)
    assert any("must have exactly 2 elements" in e for e in errs_3)

    good_slide = {"slide_number": 1, "title_fa": "تیتر اسلاید", "bullets": [["Lead:", "Valid substantive text"]]}
    assert len(validate_slide_schema(good_slide, 1)) == 0

    # 2. Defensive rendering in build_pamphlet_from_json does NOT crash even with odd-length bullets
    odd_slides = [
        {
            "slide_number": 1,
            "title_fa": "اسلاید آزمایشی بالت",
            "bullets": [
                ["یک المان"],
                ["سرتیتر", "متن اصلی", "المان سوم اضافی"],
                {"lead": "دیکشنری:", "text": "متن معتبر"}
            ]
        }
    ]
    json_path = tmp_path / "odd_bullets.json"
    import json
    json_path.write_text(json.dumps(odd_slides, ensure_ascii=False), encoding="utf-8")
    out_docx = str(tmp_path / "odd_bullets.docx")
    build_pamphlet_from_json(str(json_path), out_docx)
    assert os.path.exists(out_docx)

def test_parametric_hallucination_risk_severity_is_error():
    """
    Issue 3: Verify that PARAMETRIC_HALLUCINATION_RISK has severity 'error'
    when raw text exists but translated bullets have zero token overlap.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 1,
        "title_raw": "Pathophysiology of Cushing Disease",
        "text_lines": [
            "ACTH-secreting pituitary microadenoma",
            "Bilateral adrenal hyperplasia",
            "Loss of normal circadian cortisol rhythm"
        ]
    }
    # Completely ungrounded slide bullets (pure parametric hallucination)
    trans_slide = {
        "slide_number": 1,
        "title_fa": "پاتوفیزیولوژی بیماری کوشینگ",
        "bullets": [
            {"lead": "نکته فارماکولوژی:", "text": "اسپیرونولاکتون در نارسایی قلبی کاربرد دارد."},
            {"lead": "دیابت:", "text": "انسولین رگولار برای DKA استفاده می‌شود."}
        ]
    }

    issues = check_slide_pair(raw_slide, trans_slide, trans_db={1: trans_slide})
    hallucination_issues = [i for i in issues if i.get("type") == "PARAMETRIC_HALLUCINATION_RISK"]
    assert len(hallucination_issues) == 1
    assert hallucination_issues[0]["severity"] == "error"

def test_annotate_docx_zero_match_raises_error(tmp_path):
    """
    Issue 6: annotate_docx must raise RuntimeError if boxes > 0 but none match docx.
    """
    import json
    import docx
    from annotate_docx import annotate_docx

    doc = docx.Document()
    doc.add_paragraph("این یک پاراگراف معمولی است بدون مارکر اسلاید.")
    doc_path = str(tmp_path / "sample.docx")
    doc.save(doc_path)

    annot_json = tmp_path / "annot.json"
    annot_data = {
        "boxes": [
            {
                "before_marker": "Page_999",
                "title": "نکته رفرنس",
                "items": [["نکته:", "توضیح"]]
            }
        ]
    }
    annot_json.write_text(json.dumps(annot_data, ensure_ascii=False), encoding="utf-8")
    out_docx = str(tmp_path / "annotated.docx")

    with pytest.raises(RuntimeError, match="None of the 1 annotation boxes matched"):
        annotate_docx(doc_path, str(annot_json), out_docx)

def test_stage3_interval_overlap_rejects_boundary_touching_sections():
    """
    Verifies that Stage 3 uses interval overlap logic instead of point-proximity.
    A chunk [600, 1140] touching the start of next section [1140, 1200] has 0s overlap
    and must NOT be counted as covered. An interval [1080, 1140] (60s overlap) MUST cover it.
    """
    from verify_lecture_alignment import evaluate_chunk_coverage_gate

    chunks = [
        {
            "file": "chunk01.txt",
            "start_sec": 600.0,
            "end_sec": 1140.0,
            "tokens": {"پرولاکتین", "آدنوم", "دوپامین"}
        }
    ]
    doc_tokens = {"پرولاکتین", "آدنوم", "دوپامین"}

    # Touching boundary: next section [1140, 1200] -> overlap is 0.0s -> NOT covered
    touching_intervals = [(1140.0, 1200.0)]
    passed, cov, uncov, _, _ = evaluate_chunk_coverage_gate(
        chunks, touching_intervals, doc_tokens, strict=True
    )
    assert passed is False
    assert cov == 0.0
    assert "chunk01.txt" in uncov

    # Real overlap: section [1080, 1140] -> overlap is 60s (>= 15s) -> Covered
    overlapping_intervals = [(1080.0, 1140.0)]
    passed_ok, cov_ok, uncov_ok, _, _ = evaluate_chunk_coverage_gate(
        chunks, overlapping_intervals, doc_tokens, strict=True
    )
    assert passed_ok is True
    assert cov_ok == 1.0
    assert len(uncov_ok) == 0

def test_coarse_segment_resolution_advisory():
    """
    Verifies that when a slide covers <25% of a long audio segment (>60s),
    Stage 4 issues a SEGMENT_TEMPORAL_RESOLUTION_ADVISORY warning.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [
        {
            "start_sec": 0.0,
            "end_sec": 120.0,  # 120s long segment (> 60s)
            "text": "مبحث هورمون پرولاکتین و ترشح شیر از پستان و مهار با دوپامین در آدنوم هیپوفیز"
        }
    ]
    slides = [
        {
            "slide_number": 1,
            "audio_time_range": "00:00 - 00:10",  # 10s slide duration -> 10/120 = 8.3% (< 25%)
            "spoken_lecture": "مبحث هورمون پرولاکتین و ترشح شیر در این اسلاید مطرح شده است."
        }
    ]

    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    assert stats["low_temporal_resolution_slides"] == 1
    res_issues = [i for i in issues if i.get("type") == "SEGMENT_TEMPORAL_RESOLUTION_ADVISORY"]
    assert len(res_issues) == 1
    assert res_issues[0]["severity"] == "review_required"
    assert res_issues[0]["slide_number"] == 1


def test_cluster_slides_grounding_inherits_parent_lecture():
    """
    Verifies that multi-slide clusters (where child slides reference parent_lecture_slide)
    properly inherit audio timing and spoken lecture for concept grounding without
    triggering NO_AUDIO_ANCHOR, SLIDE_SPOKEN_LECTURE_EMPTY, or TEMPORAL_MONOTONICITY_REGRESSION.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [
        {
            "start_sec": 600.0,
            "end_sec": 900.0,
            "text": "بررسی جامع محور هیپوتالاموس و هیپوفیز و ترشح هورمون رشد و فاکتور رشد شبه انسولین"
        }
    ]
    slides = [
        {
            "slide_number": 10,
            "audio_time_range": "10:00 - 15:00",
            "spoken_lecture": "استاد در این بخش به بررسی جامع محور هیپوتالاموس و هیپوفیز و ترشح هورمون رشد پرداختند."
        },
        {
            "slide_number": 11,
            "parent_lecture_slide": 10,
        },
        {
            "slide_number": 12,
            "parent_lecture_slide": 10,
        }
    ]

    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    errors = [i for i in issues if i.get("severity") == "error"]
    assert len(errors) == 0, f"Expected 0 errors for clustered slides, got: {errors}"
    assert stats["passed_slides"] == 3
    assert stats["failed_slides"] == 0


def test_create_slide_pamphlet_deduplicates_cluster_and_identical_lectures(tmp_path):
    """
    Verifies that create_slide_pamphlet.py does not repeat the spoken lecture banner
    when consecutive slides share identical spoken_lecture or declare parent_lecture_slide.
    """
    import json
    import docx
    from create_slide_pamphlet import build_pamphlet_from_json

    identical_lecture = "توضیحات مفصل استاد درباره تنظیم ترشح هورمون رشد در کودکان و نوجوانان."
    slides = [
        {
            "slide_number": 1,
            "title_fa": "اسلاید اول مبحث",
            "spoken_lecture": identical_lecture,
            "bullets": [{"lead": "نکته:", "text": "هورمون رشد"}]
        },
        {
            "slide_number": 2,
            "title_fa": "اسلاید دوم مبحث",
            "spoken_lecture": identical_lecture,
            "bullets": [{"lead": "نکته دوم:", "text": "گیرنده GHR"}]
        },
        {
            "slide_number": 3,
            "title_fa": "اسلاید سوم مبحث",
            "parent_lecture_slide": 1,
            "bullets": [{"lead": "نکته سوم:", "text": "سوماتواستاتین"}]
        }
    ]

    json_path = tmp_path / "test_cluster_slides.json"
    json_path.write_text(json.dumps(slides, ensure_ascii=False), encoding="utf-8")
    out_docx = tmp_path / "test_cluster_out.docx"

    build_pamphlet_from_json(str(json_path), str(out_docx))

    doc = docx.Document(str(out_docx))
    matching_paras = [p for p in doc.paragraphs if "توضیحات مفصل استاد درباره تنظیم" in p.text]
    assert len(matching_paras) == 1, f"Expected spoken lecture to be rendered exactly ONCE, but found {len(matching_paras)} times!"
    assert len(doc.tables) >= 3


def test_image_text_bearing_slide_exempt_from_phantom_hallucination():
    """
    Verifies that an image-text-bearing slide (slide with empty digital text but confirmed
    OCR labels/captions) does NOT trigger PHANTOM_CONTENT_HALLUCINATION when translated bullets
    match the OCR evidence.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 77,
        "title_raw": "Slide 77",
        "text_lines": [],  # Empty digital text
        "ocr_text_lines": [
            "Hashimoto thyroiditis with extensive lymphocytic infiltration",
            "Hurthle cell metaplasia and germinal center formation"
        ],
        "has_images": True,
        "has_image_text": True,
        "is_image_text_bearing": True,
        "is_pure_visual": False
    }

    trans_slide = {
        "slide_number": 77,
        "title_fa": "تیروئیدیت هاشیموتو و ارتشاح لنفوسیتی",
        "title_en": "Hashimoto thyroiditis",
        "bullets": [
            {"lead": "پاتولوژی:", "text": "ارتشاح گسترده سلول های لنفوسیتی (lymphocytic infiltration) در فولیکول ها"},
            {"lead": "متاپلازی:", "text": "تشکیل مراکز زایا و تغییرات سلول های هورتل (Hurthle cell metaplasia)"}
        ]
    }

    issues = check_slide_pair(raw_slide, trans_slide)
    phantom_errs = [i for i in issues if i.get("type") == "PHANTOM_CONTENT_HALLUCINATION"]
    assert len(phantom_errs) == 0, f"Expected 0 phantom hallucination errors for image-text-bearing slide, got: {phantom_errs}"


def test_pure_visual_slide_without_ocr_fails_fabricated_bullets():
    """
    Verifies that a confirmed pure visual slide (zero digital text and zero OCR text)
    correctly triggers PHANTOM_CONTENT_HALLUCINATION if an agent fabricates bullets
    without marking needs_student_review.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 88,
        "title_raw": "Slide 88",
        "text_lines": [],
        "ocr_text_lines": [],
        "has_images": True,
        "has_image_text": False,
        "is_pure_visual": True,
        "is_image_only": True
    }

    trans_slide = {
        "slide_number": 88,
        "title_fa": "اسلاید تصویری بدون متن",
        "bullets": [
            {"lead": "نکته اختراعی:", "text": "این متن از خود مدل ساخته شده و در تصویر وجود ندارد"}
        ]
    }

    issues = check_slide_pair(raw_slide, trans_slide)
    phantom_errs = [i for i in issues if i.get("type") == "PHANTOM_CONTENT_HALLUCINATION"]
    assert len(phantom_errs) == 1, "Expected 1 PHANTOM_CONTENT_HALLUCINATION error for fabricated bullets on pure visual slide"
    assert phantom_errs[0]["severity"] == "error"


def test_image_table_triggers_missing_table_data_if_table_data_absent():
    """
    Verifies that when a slide is flagged with has_image_table: true,
    omitting table_data triggers a MISSING_TABLE_DATA advisory.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 78,
        "title_raw": "Robbins Table 20.5",
        "text_lines": [],
        "ocr_text_lines": ["Table 20.5 Diagnostic Criteria for Diabetes Mellitus", "FPG >= 126 mg/dL", "2-h PG >= 200 mg/dL"],
        "has_images": True,
        "has_tables": True,
        "has_image_table": True,
        "has_image_text": True
    }

    trans_slide = {
        "slide_number": 78,
        "title_fa": "جدول معیارهای تشخیصی دیابت رابینز",
        "title_en": "Table 20.5 Diagnostic Criteria",
        "bullets": [{"lead": "معیار:", "text": "قند خون ناشتا بالای 126"}]
        # table_data is missing!
    }

    issues = check_slide_pair(raw_slide, trans_slide)
    table_issues = [i for i in issues if i.get("type") == "MISSING_TABLE_DATA"]
    assert len(table_issues) == 1, "Expected MISSING_TABLE_DATA warning when has_image_table is present without table_data"


def test_slide_with_matching_title_but_omitted_body_fails_50_percent_recall():
    """
    Exact simulation of the Slide 79 blindspot bug:
    Raw slide has 15 substantive concepts across title and 4 bullets.
    Translated slide matches the title English words (len(common) == 5),
    but omitted the 4 bullets entirely (replaced with generic sentences).
    Under v4.7.0 this passed because common > 0.
    Under v4.8.0 this must FAIL with SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY because recall < 50%.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 79,
        "title_raw": "MANAGEMENT OF CHOLESTEROL TO PREVENT CARDIOVASCULAR DISEASE",
        "text_lines": [
            "Adults 20 years or older: Lifestyle management and statin therapy",
            "High-intensity statin: Atorvastatin 40 to 80 mg daily",
            "Secondary prevention in established atherosclerotic cardiovascular disease",
            "Target LDL-C reduction of at least 50%"
        ],
        "ocr_text_lines": []
    }

    # Translated slide with matching English title but generic bullets omitting the key terms
    bad_trans_slide = {
        "slide_number": 79,
        "title_fa": "مدیریت کلسترول جهت پیشگیری از بیماری های قلبی عروقی",
        "title_en": "MANAGEMENT OF CHOLESTEROL TO PREVENT CARDIOVASCULAR DISEASE",
        "bullets": [
            {"lead": "نکته کلی:", "text": "چربی خون بسیار مهم است و پزشک باید وضعیت بیمار را پیگیری نماید."},
            {"lead": "اهمیت بالینی:", "text": "اصلاح تغذیه و تحرک در سلامت انسان نقش اساسی ایفا می کند."}
        ]
    }

    issues = check_slide_pair(raw_slide, bad_trans_slide)
    recall_issues = [i for i in issues if i.get("type") == "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY"]
    assert len(recall_issues) == 1, f"Expected SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY for Slide 79 blindspot, got: {issues}"
    issue = recall_issues[0]
    assert issue["severity"] == "error"
    assert issue["recall_ratio"] < 0.50
    assert issue["required_threshold"] == 0.50
    assert "atorvastatin" in [t.lower() for t in issue["missing_tokens"]] or "statin" in [t.lower() for t in issue["missing_tokens"]]
    assert issue["source_category"] == "missing_from_translation"


def test_slide_with_full_translation_passes_50_percent_recall():
    """
    Verifies that a slide with faithful translation of body bullets
    easily surpasses the 50% substantive recall threshold and passes without error.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 79,
        "title_raw": "MANAGEMENT OF CHOLESTEROL TO PREVENT CARDIOVASCULAR DISEASE",
        "text_lines": [
            "Adults 20 years or older: Lifestyle management and statin therapy",
            "High-intensity statin: Atorvastatin 40 to 80 mg daily",
            "Secondary prevention in established atherosclerotic cardiovascular disease",
            "Target LDL-C reduction of at least 50%"
        ],
        "ocr_text_lines": []
    }

    good_trans_slide = {
        "slide_number": 79,
        "title_fa": "مدیریت کلسترول جهت پیشگیری از بیماری های قلبی عروقی",
        "title_en": "MANAGEMENT OF CHOLESTEROL TO PREVENT CARDIOVASCULAR DISEASE",
        "bullets": [
            {"lead": "اصلاح سبک زندگی و استاتین (Lifestyle management & Statin):", "text": "در بالغین بالای 20 سال (Adults 20 years or older) استاتین‌تراپی تجویز می‌شود."},
            {"lead": "استاتین پرتوان (High-intensity statin):", "text": "آتورواستاتین (Atorvastatin 40-80 mg) روزانه خط اول است."},
            {"lead": "پیشگیری ثانویه (Secondary prevention):", "text": "در بیماری آترواسکلروتیک قلبی عروقی جهت کاهش حداقل 50% در LDL-C هدف‌گذاری می‌گردد."}
        ]
    }

    issues = check_slide_pair(raw_slide, good_trans_slide)
    recall_issues = [i for i in issues if i.get("type") == "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY"]
    assert len(recall_issues) == 0, f"Expected 0 recall issues for faithful translation, got: {recall_issues}"


def test_missing_tokens_distinguishes_digital_vs_ocr_source():
    """
    Verifies that when missing tokens originate predominantly from OCR diagrams,
    the diagnostic category correctly flags 'missing_from_source_extraction'.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 62,
        "title_raw": "Dyslipidemia Secondary Causes",
        "text_lines": ["Secondary causes overview"],
        "ocr_text_lines": [
            "Hypothyroidism elevated LDL",
            "Nephrotic syndrome massive proteinuria",
            "Cholestatic liver disease",
            "Cushing syndrome cortisol excess"
        ]
    }

    # Only translated the digital line
    trans_slide = {
        "slide_number": 62,
        "title_fa": "علل ثانویه دیس لیپیدمی",
        "title_en": "Dyslipidemia Secondary Causes",
        "bullets": [
            {"lead": "کلیات:", "text": "بررسی علل ثانویه (Secondary causes overview)"}
        ]
    }

    issues = check_slide_pair(raw_slide, trans_slide)
    recall_issues = [i for i in issues if i.get("type") == "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY"]
    assert len(recall_issues) == 1
    issue = recall_issues[0]
    assert issue["source_category"] == "missing_from_source_extraction"
    assert len(issue["missing_from_ocr"]) > len(issue["missing_from_digital"])


def test_substantive_recall_with_needs_student_review_and_allow_review():
    """
    Verifies the 3-state lifecycle for recall deficiency:
    - Default (allow_review=False): severity is 'error' (FAILED_HARD).
    - With allow_review=True on a slide with needs_student_review: true: severity is downgraded to 'warning'.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 95,
        "title_raw": "Complex Microscopic Pathology",
        "text_lines": [
            "Psammoma bodies concentric calcification",
            "Ground-glass nuclei Orphan Annie eyes",
            "Nuclear pseudoinclusions"
        ]
    }

    trans_slide = {
        "slide_number": 95,
        "title_fa": "پاتولوژی میکروسکوپی پیچیده",
        "title_en": "Complex Microscopic Pathology",
        "needs_student_review": True,
        "bullets": [
            {"lead": "نمای سلولی:", "text": "مشاهده هسته باز"}
        ]
    }

    # 1. Without allow_review -> Hard error
    issues_strict = check_slide_pair(raw_slide, trans_slide, allow_review=False)
    rec_strict = [i for i in issues_strict if i.get("type") == "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY"]
    assert len(rec_strict) == 1
    assert rec_strict[0]["severity"] == "error"

    # 2. With allow_review -> Warning (REVIEW_REQUIRED)
    issues_review = check_slide_pair(raw_slide, trans_slide, allow_review=True)
    rec_review = [i for i in issues_review if i.get("type") == "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY"]
    assert len(rec_review) == 1
    assert rec_review[0]["severity"] == "warning"


def test_temporal_topic_displacement_advisory_emitted_without_mutating_slides():
    """
    Verifies that when audio during Slide 1's timeframe discusses Slide 2's concepts
    (e.g., Insulin, beta cells, HbA1c, pancreas) far more than Slide 1's content (Thyroid),
    TEMPORAL_TOPIC_DISPLACEMENT_ADVISORY is emitted while keeping slide texts 100% immutable.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [{
        "start_sec": 0,
        "end_sec": 120,
        "text": "استاد در این بازه انسولین، سلول های بتا، هموگلوبین ای وان سی (HbA1c) و پانکراس را با جزئیات تدریس کردند."
    }]

    slides = [
        {
            "slide_number": 1,
            "audio_time_range": "00:00 - 02:00",
            "title_fa": "هورمون های تیروئید",
            "title_en": "Thyroid Hormones",
            "bullets": [
                {"lead": "تیروئید:", "text": "تیروکسین و تری‌یدوتیرونین و گواتر"}
            ],
            "spoken_lecture": "استاد در این بازه انسولین و سلول های بتا و HbA1c و پانکراس را توضیح دادند."
        },
        {
            "slide_number": 2,
            "audio_time_range": "02:00 - 04:00",
            "title_fa": "هورمون های پانکراس و انسولین",
            "title_en": "Pancreatic Hormones & Insulin",
            "bullets": [
                {"lead": "انسولین:", "text": "سلول های بتا در پانکراس انسولین ترشح کرده و HbA1c را پایش می کنند."}
            ],
            "spoken_lecture": "در ادامه مبحث انسولین پیگیری شد."
        }
    ]

    import copy
    slides_before = copy.deepcopy(slides)

    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    disp_issues = [i for i in issues if i.get("type") == "TEMPORAL_TOPIC_DISPLACEMENT_ADVISORY"]
    assert len(disp_issues) >= 1, f"Expected TEMPORAL_TOPIC_DISPLACEMENT_ADVISORY, got: {issues}"
    assert disp_issues[0]["slide_number"] == 1
    assert disp_issues[0]["displaced_to_slide"] == 2
    assert stats["temporal_topic_displacement_slides"] >= 1

    # Immutability verification: Slide contents must not be mutated!
    assert slides == slides_before, "Slide texts were mutated by displacement detection! Immutability violated!"


def test_substantive_tokens_filters_english_prose_stopwords():
    """
    Verifies that extract_substantive_tokens filters routine English prose verbs and fillers
    (cannot, provide, enough, replace, losses, under, circumstances, directed) while preserving
    genuine clinical entities, chemical notations, and dosages.
    Also verifies that a pure academic Persian translation passes the 50% recall gate without
    needing to paste English clauses into parentheses.
    """
    from text_utils import extract_substantive_tokens, extract_tokens
    from verify_slide_alignment import check_slide_pair

    raw_text = (
        "When the calcium level is >13 mg/dL, calcification in kidneys, skin, vessels "
        "cannot provide enough capacity to replace losses under any circumstances directed by homeostatic control."
    )

    all_tokens = extract_tokens([raw_text])
    substantive = extract_substantive_tokens([raw_text])

    # Prose verbs and fillers must be excluded from substantive tokens
    for prose_word in ["cannot", "provide", "enough", "capacity", "replace", "losses", "under", "circumstances", "directed", "when", "level"]:
        assert prose_word not in substantive, f"Prose word '{prose_word}' should have been filtered out of substantive tokens!"

    # Genuine medical concepts, dosages, and organs must be kept
    assert "calcium" in substantive
    assert "calcification" in substantive
    assert "kidneys" in substantive
    assert "vessels" in substantive
    assert "mg/dl" in substantive

    # Verify that clean academic Persian translation passes check_slide_pair with 0 recall errors
    raw_slide = {
        "slide_number": 42,
        "title_raw": "Hypercalcemia Complications",
        "text_lines": [raw_text]
    }
    trans_slide = {
        "slide_number": 42,
        "title_fa": "عوارض هیپرکلسمی شدید",
        "title_en": "Hypercalcemia Complications",
        "bullets": [
            {
                "lead": "رسوب بافتی کلسیم:",
                "text": "سطح کلسیم (Calcium) بالای ۱۳ میلی‌گرم بر دسی‌لیتر منجر به کلسیفیکاسیون در کلیه‌ها، پوست و عروق خونی می‌شود."
            }
        ]
    }

    issues = check_slide_pair(raw_slide, trans_slide)
    recall_errors = [i for i in issues if i.get("type") in ("SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY", "PARAMETRIC_HALLUCINATION_RISK")]
    assert len(recall_errors) == 0, f"Expected clean Persian translation to pass recall, but got: {recall_errors}"


def test_adversarial_parenthetical_clause_violation_triggers_hard_error():
    """
    Verifies that when an agent attempts to cheat the recall test by copy-pasting
    full English sentences or clauses inside parentheses, the Anti-Clause Parentheses Gate
    triggers a hard error (PARENTHETICAL_CLAUSE_VIOLATION).
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 43,
        "title_raw": "Severe Hypercalcemia",
        "text_lines": ["When calcium exceeds 13 mg/dL, calcification occurs in kidneys, skin, and vessels."]
    }

    # Bullet with full English clause pasted inside parentheses
    trans_cheating = {
        "slide_number": 43,
        "title_fa": "هیپرکلسمی شدید",
        "title_en": "Severe Hypercalcemia",
        "bullets": [
            {
                "lead": "رسوب کلسیم:",
                "text": "رسوب بافتی (When calcium exceeds 13 mg/dL, calcification occurs in kidneys, skin, and vessels) رخ می‌دهد."
            }
        ]
    }

    issues = check_slide_pair(raw_slide, trans_cheating)
    clause_violations = [i for i in issues if i.get("type") == "PARENTHETICAL_CLAUSE_VIOLATION"]
    assert len(clause_violations) >= 1, f"Expected PARENTHETICAL_CLAUSE_VIOLATION, got: {issues}"
    assert clause_violations[0]["severity"] == "error"
    assert clause_violations[0]["slide_number"] == 43

    # Bullet with a 3-word clause containing a clause marker verb ("which causes pain")
    trans_clause_marker = {
        "slide_number": 43,
        "title_fa": "هیپرکلسمی شدید",
        "title_en": "Severe Hypercalcemia",
        "bullets": [
            {
                "lead": "رسوب کلسیم:",
                "text": "رسوب در پوست (which causes pain) ایجاد می‌شود."
            }
        ]
    }
    issues_marker = check_slide_pair(raw_slide, trans_clause_marker)
    clause_marker_violations = [i for i in issues_marker if i.get("type") == "PARENTHETICAL_CLAUSE_VIOLATION"]
    assert len(clause_marker_violations) >= 1, f"Expected PARENTHETICAL_CLAUSE_VIOLATION for 'which causes pain', got: {issues_marker}"


def test_valid_concise_medical_parentheses_pass_cleanly():
    """
    Verifies that legitimate concise medical terms, drug names, and anatomical entities
    in parentheses (<= 4 words without sentence clauses) pass without triggering any violations.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 44,
        "title_raw": "Parathyroid Pathology & Therapy",
        "text_lines": [
            "Duodenum absorption",
            "Corrected calcium formula",
            "Brown Tumors and Osteitis fibrosa cystica",
            "Multiple Endocrine Neoplasia Type 1",
            "Cinacalcet therapy and PTH reduction"
        ]
    }

    trans_valid = {
        "slide_number": 44,
        "title_fa": "پاتولوژی و درمان پاراتیروئید",
        "title_en": "Parathyroid Pathology & Therapy",
        "bullets": [
            {"lead": "جذب روده‌ای:", "text": "جذب فعال در دئودنوم (Duodenum) رخ می‌دهد."},
            {"lead": "محاسبه آزمایشگاهی:", "text": "محاسبه کلسیم اصلاح‌شده (Corrected calcium) الزامی است."},
            {"lead": "ضایعات استخوانی:", "text": "ایجاد تومور قهوه‌ای (Brown Tumors) و استئیت فیبروزا سیستیکا (Osteitis fibrosa cystica)."},
            {"lead": "سندرم ژنتیکی:", "text": "ارتباط با نئوپلازی چندگانه غدد درون‌ریز (Multiple Endocrine Neoplasia Type 1)."},
            {"lead": "درمان دارویی:", "text": "تجویز داروی سیناکلست (Cinacalcet) جهت مهار پاراتورمون (PTH)."}
        ]
    }

    issues = check_slide_pair(raw_slide, trans_valid)
    clause_violations = [i for i in issues if i.get("type") == "PARENTHETICAL_CLAUSE_VIOLATION"]
    assert len(clause_violations) == 0, f"Expected 0 PARENTHETICAL_CLAUSE_VIOLATION for valid medical terms, got: {clause_violations}"


def test_slide_45_table_omission_triggers_incomplete_table_transcription():
    """
    Simulation of Slide 45 Bug (Harrison Table: Classification of Causes of Hypercalcemia).
    Verifies that when a slide contains diagnostic table rows (e.g. Aluminum intoxication,
    Lithium therapy, Sarcoidosis, Multiple myeloma) and key clinical rows are omitted,
    the verifier raises an INCOMPLETE_TABLE_TRANSCRIPTION error.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide_45 = {
        "slide_number": 45,
        "title_raw": "Classification of Causes of Hypercalcemia",
        "text_lines": ["Classification of Causes of Hypercalcemia"],
        "ocr_text_lines": [
            "I. Parathyroid-related: Primary hyperparathyroidism, Lithium therapy, Familial hypocalciuric hypercalcemia",
            "II. Malignancy-related: Solid tumor metastases breast, lung, kidney; Hematologic multiple myeloma, lymphoma, leukemia",
            "III. Vitamin D-related: Vitamin D intoxication, 1,25(OH)2D sarcoidosis",
            "IV. Associated with Renal Failure: Severe secondary hyperparathyroidism, Aluminum intoxication, Milk-alkali syndrome"
        ],
        "has_images": True,
        "has_tables": True,
        "has_image_table": True,
        "has_image_text": True
    }

    # Deficient translation that omitted the renal failure rows including Aluminum intoxication
    trans_deficient_45 = {
        "slide_number": 45,
        "title_fa": "طبقه‌بندی علل هایپرکلسمی",
        "title_en": "Classification of Causes of Hypercalcemia",
        "bullets": [],
        "table_data": {
            "headers": ["دسته علل", "اتیولوژی‌های اختصاصی"],
            "rows": [
                {"cols": ["وابسته به پاراتیروئید", "هایپرپاراتیروئیدیسم اولیه و درمان با لیتیوم"]},
                {"cols": ["وابسته به بدخیمی", "تومورهای توپر پستان، ریه، کلیه"]}
                # Renal failure / Aluminum intoxication omitted!
            ]
        }
    }

    issues = check_slide_pair(raw_slide_45, trans_deficient_45)
    incomplete_errs = [i for i in issues if i.get("type") == "INCOMPLETE_TABLE_TRANSCRIPTION"]
    assert len(incomplete_errs) >= 1, f"Expected INCOMPLETE_TABLE_TRANSCRIPTION error for omitted table rows, got: {issues}"
    assert incomplete_errs[0]["severity"] == "error"
    assert "Aluminum" in str(incomplete_errs[0].get("message")) or "aluminum" in str(incomplete_errs[0].get("message")).lower() or incomplete_errs[0]["type"] == "INCOMPLETE_TABLE_TRANSCRIPTION"


def test_slide_45_complete_table_transcription_passes():
    """
    Verifies that when all subcategories from Harrison Table 45 (including Aluminum intoxication,
    Lithium therapy, Sarcoidosis, Multiple myeloma) are fully translated in table_data,
    the slide passes with 0 errors.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide_45 = {
        "slide_number": 45,
        "title_raw": "Classification of Causes of Hypercalcemia",
        "text_lines": ["Classification of Causes of Hypercalcemia"],
        "ocr_text_lines": [
            "I. Parathyroid-related: Primary hyperparathyroidism, Lithium therapy, Familial hypocalciuric hypercalcemia",
            "II. Malignancy-related: Solid tumor metastases breast, lung, kidney; Hematologic multiple myeloma, lymphoma, leukemia",
            "III. Vitamin D-related: Vitamin D intoxication, 1,25(OH)2D sarcoidosis",
            "IV. Associated with Renal Failure: Severe secondary hyperparathyroidism, Aluminum intoxication, Milk-alkali syndrome"
        ],
        "has_images": True,
        "has_tables": True,
        "has_image_table": True,
        "has_image_text": True
    }

    trans_complete_45 = {
        "slide_number": 45,
        "title_fa": "طبقه‌بندی علل هایپرکلسمی",
        "title_en": "Classification of Causes of Hypercalcemia",
        "bullets": [],
        "table_data": {
            "headers": ["دسته‌بندی اصلی", "علل و بیماری‌های اختصاصی"],
            "rows": [
                {"merged": True, "text": "I. علل وابسته به پاراتیروئید (Parathyroid-related)"},
                {"cols": ["هایپرپاراتیروئیدیسم اولیه", "آدنوم منفرد، هایپرپلازی و کارسینوما"]},
                {"cols": ["درمان با لیتیوم", "کاهش حساسیت گیرنده‌های کلسیم"]},
                {"cols": ["هایپرکلسمی هایپوکلسیمیک فامیلیال", "جهش در گیرنده سنجش کلسیم (FHH)"]},
                {"merged": True, "text": "II. علل وابسته به بدخیمی (Malignancy-related)"},
                {"cols": ["متاستاز تومورهای توپر به استخوان", "سرطان پستان (Breast cancer) و ریه"]},
                {"cols": ["ترشح هورمونی پپتید وابسته به PTH", "تومورهای بدخیم ریه و کلیه (Kidney)"]},
                {"cols": ["بدخیمی‌های خونی", "مولتیپل میلوما (Multiple myeloma)، لنفوم و لوسمی"]},
                {"merged": True, "text": "III. علل مرتبط با ویتامین دی (Vitamin D-related)"},
                {"cols": ["مسمومیت با ویتامین D", "مصرف بیش از حد و هایپرویتامینوز"]},
                {"cols": ["افزایش سنتز متابولیت فعال", "بیماری سارکوئیدوز (Sarcoidosis) و گرانولوماتوز"]},
                {"merged": True, "text": "IV. همراه با نارسایی کلیوی (Associated with Renal Failure)"},
                {"cols": ["هایپرپاراتیروئیدیسم ثانویه شدید", "نارسایی مزمن کلیوی"]},
                {"cols": ["مسمومیت با آلومینیوم", "تجویز آلومینیوم در بیماران دیالیزی (Aluminum intoxication)"]},
                {"cols": ["سندرم شیر-قلیا", "مصرف همزمان مقادیر زیاد کلسیم و آنتی‌اسیدهای قابل جذب"]}
            ]
        }
    }

    issues = check_slide_pair(raw_slide_45, trans_complete_45)
    errors = [i for i in issues if i.get("severity") == "error"]
    assert len(errors) == 0, f"Expected 0 errors for complete slide 45 table, got: {errors}"


def test_visual_asset_audit_triggers_when_chart_image_missing():
    """Verifies VISUAL_ASSET_AUDIT emits a warning when a slide has has_charts: True but no image asset exists."""
    raw_item = {
        "slide_number": 39,
        "title_raw": "Microvascular and Macrovascular Risk Curve",
        "text_lines": ["HbA1c risk correlation curve"],
        "has_charts": True,
        "has_images": True
    }
    trans_item = {
        "slide_number": 39,
        "title_fa": "نمودار مقایسه شیب بروز عوارض",
        "title_en": "Microvascular and Macrovascular Risk Curve",
        "bullets": [
            {"lead": "نمودار بالینی", "text": "همبستگی مستقیم میزان قند و عوارض میکروواسکولار"}
        ]
    }
    issues = check_slide_pair(raw_item, trans_item, img_dir=None)
    assert any(i.get("type") == "VISUAL_ASSET_AUDIT" and i.get("severity") == "warning" for i in issues)


def test_visual_asset_audit_passes_when_image_resolved(tmp_path):
    """Verifies VISUAL_ASSET_AUDIT passes when img_path points to an existing file."""
    fake_img = str(tmp_path / "slide_39_img.png")
    with open(fake_img, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\nfake")

    raw_item = {
        "slide_number": 39,
        "title_raw": "Microvascular and Macrovascular Risk Curve",
        "text_lines": ["HbA1c risk correlation curve"],
        "has_charts": True,
        "img_path": fake_img
    }
    trans_item = {
        "slide_number": 39,
        "title_fa": "نمودار مقایسه شیب بروز عوارض",
        "title_en": "Microvascular and Macrovascular Risk Curve",
        "img_path": fake_img,
        "bullets": [
            {"lead": "نمودار بالینی", "text": "همبستگی مستقیم میزان قند و عوارض میکروواسکولار"}
        ]
    }
    issues = check_slide_pair(raw_item, trans_item)
    assert not any(i.get("type") == "VISUAL_ASSET_AUDIT" for i in issues)


def test_ungrounded_table_row_content_catches_hallucinated_grade_0():
    """Verifies that UNGROUNDED_TABLE_ROW_CONTENT catches hallucinated Grade 0 in Wagner classification."""
    raw_item = {
        "slide_number": 32,
        "title_raw": "Wagner Ulcer Classification System",
        "text_lines": [
            "Wagner Ulcer Classification System",
            "Grade 1: Superficial ulcer",
            "Grade 2: Deep ulcer penetrating to tendon or capsule",
            "Grade 3: Deep ulcer with abscess or osteomyelitis",
            "Grade 4: Gangrene of forefoot",
            "Grade 5: Extensive gangrene of entire foot"
        ],
        "has_tables": True
    }
    trans_item = {
        "slide_number": 32,
        "title_fa": "سیستم طبقه‌بندی زخم واگنر",
        "title_en": "Wagner Ulcer Classification System",
        "table_data": {
            "headers": ["درجه زخم", "توصیف بالینی"],
            "rows": [
                {"cols": ["گرید ۰", "پای در معرض خطر بدون ضایعه یا زخم باز"]},
                {"cols": ["گرید ۱", "زخم سطحی درم"]},
                {"cols": ["گرید ۲", "زخم عمقی درگیرکننده تاندون"]},
                {"cols": ["گرید ۳", "زخم عمقی همراه با استئومیلیت"]},
                {"cols": ["گرید ۴", "گانگرن موضعی قدام پا"]},
                {"cols": ["گرید ۵", "گانگرن وسیع تمام پا"]}
            ]
        }
    }
    issues = check_slide_pair(raw_item, trans_item)
    errs = [i for i in issues if i.get("type") == "UNGROUNDED_TABLE_ROW_CONTENT"]
    assert len(errs) >= 1
    assert errs[0]["slide_number"] == 32
    assert "گرید ۰" in errs[0].get("hallucinated_item", "")


def test_unprocessed_english_clause_violation_catches_unparenthesized_english():
    """Verifies that UNPROCESSED_ENGLISH_CLAUSE_VIOLATION catches raw English clauses left outside parentheses."""
    raw_item = {
        "slide_number": 53,
        "title_raw": "Cardiorenal Paradigm Shift",
        "text_lines": ["The paradigm shift from glycemic control to organ protection in diabetes management"],
        "has_images": True
    }
    trans_item = {
        "slide_number": 53,
        "title_fa": "تحول رویکرد قلبی کلیوی",
        "title_en": "Cardiorenal Paradigm Shift",
        "bullets": [
            {"lead": "نکته مهم", "text": "در مدیریت نوین بیماری The Paradigm Shift from Glycemic Control to Organ Protection بسیار کلیدی است."}
        ]
    }
    issues = check_slide_pair(raw_item, trans_item)
    errs = [i for i in issues if i.get("type") == "UNPROCESSED_ENGLISH_CLAUSE_VIOLATION"]
    assert len(errs) >= 1
    assert errs[0]["slide_number"] == 53
    assert "Paradigm Shift" in errs[0].get("raw_english_content", "")


def test_bilingual_concept_recall_passes_clean_persian_translation():
    """Verifies clean Persian translations of technical concepts satisfy recall without raw English."""
    from text_utils import evaluate_concept_overlap, extract_tokens
    
    raw_text = "Aircast pneumatic walker with diabetic conversion kit for ulcer offloading"
    raw_tokens = extract_tokens([raw_text])
    
    # Fluent Persian translation with zero English words
    trans_persian = "استفاده از بریس و واکر بادی پنوماتیک همراه با کیت تبدیل پای دیابتی جهت کاهش فشار روی زخم"
    trans_tokens = extract_tokens([trans_persian])
    
    common = evaluate_concept_overlap(raw_tokens, trans_tokens, trans_persian)
    recall = len(common) / max(1, len(raw_tokens))
    assert recall >= 0.50, f"Expected recall >= 50% for fluent Persian translation, got {recall:.2f}"


def test_duplicate_ref_title_prefix_triggers_non_blocking_advisory_and_auto_sanitizes_in_docx(tmp_path):
    """
    Verifies that duplicate reference note prefixes (e.g. '💡 شرح تکمیلی رفرنس (هاریسون):')
    trigger a non-blocking diagnostic advisory warning in verify_slide_alignment.py,
    exit code remains 0, and the pamphlet compiler auto-sanitizes the text so the
    docx output does not contain dual prepended titles.
    """
    import subprocess
    import json
    import docx
    from create_slide_pamphlet import build_pamphlet_from_json

    raw_data = [
        {
            "slide_number": 1,
            "title": "Adrenal Cortex Physiology",
            "text_lines": ["Adrenal cortex steroid synthesis and regulation"]
        }
    ]
    trans_data = [
        {
            "slide_number": 1,
            "title_en": "Adrenal Cortex Physiology",
            "title_fa": "فیزیولوژی قشر آدرنال",
            "bullets": [
                {
                    "lead": "تنظیم استروئیدها:",
                    "body": "سنتز و تنظیم هورمون‌های کورتیکواستروئیدی قشر آدرنال."
                }
            ],
            "ref_note": "💡 شرح تکمیلی رفرنس (هاریسون) جهت تفهیم مبحث: قشر غده فوق‌کلیوی از سه رده هورمونی استروئیدی تشکیل شده است که هومئوستاز را تنظیم می‌نمایند."
        }
    ]

    raw_file = tmp_path / "raw.json"
    trans_file = tmp_path / "trans.json"
    diag_file = tmp_path / "diag.json"
    out_docx = tmp_path / "out.docx"

    raw_file.write_text(json.dumps(raw_data, ensure_ascii=False), encoding="utf-8")
    trans_file.write_text(json.dumps(trans_data, ensure_ascii=False), encoding="utf-8")

    script_path = os.path.abspath(os.path.join(SCRIPTS_DIR, "verify_slide_alignment.py"))
    res = subprocess.run([
        sys.executable, script_path,
        "--raw", str(raw_file),
        "--translated", str(trans_file),
        "--diagnostic-json", str(diag_file)
    ], capture_output=True, text=True, encoding="utf-8")

    # Must be non-blocking (exit code 0)
    assert res.returncode == 0, f"Expected returncode 0, got {res.returncode}. Output:\n{res.stdout}\n{res.stderr}"

    with open(diag_file, "r", encoding="utf-8") as df:
        diag = json.load(df)

    # Must contain DUPLICATE_REF_TITLE_PREFIX advisory warning
    assert any(w.get("warning_type") == "DUPLICATE_REF_TITLE_PREFIX" for w in diag.get("warnings", [])), (
        f"Expected DUPLICATE_REF_TITLE_PREFIX in warnings: {diag.get('warnings')}"
    )

    # Now verify pamphlet compilation sanitizes ref_note and prevents dual prepending
    build_pamphlet_from_json(str(trans_file), str(out_docx), ref_book="هاریسون")
    doc = docx.Document(str(out_docx))

    ref_note_paragraphs = []
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    if "شرح تکمیلی رفرنس" in p.text:
                        ref_note_paragraphs.append(p.text)

    assert len(ref_note_paragraphs) == 1
    p_text = ref_note_paragraphs[0]
    # Check that "شرح تکمیلی رفرنس" appears EXACTLY ONCE in the paragraph
    assert p_text.count("شرح تکمیلی رفرنس") == 1, f"Expected 'شرح تکمیلی رفرنس' exactly once, found multiple in: {p_text}"
    assert "قشر غده فوق‌کلیوی از سه رده هورمونی" in p_text


def test_sanitize_presentation_text_encodings_and_dashes():
    """Verifies that sanitize_presentation_text resolves \ufffd in ranges, unicode dashes, and smart quotes."""
    from text_utils import sanitize_presentation_text

    raw1 = "prevalence of 2\ufffd5% in general population"
    clean1 = sanitize_presentation_text(raw1)
    assert clean1 == "prevalence of 2-5% in general population"

    raw2 = "adrenal \ufffdincidentalomas,\ufffd are common"
    clean2 = sanitize_presentation_text(raw2)
    assert clean2 == 'adrenal "incidentalomas," are common'

    raw3 = "range: 0.5–2% with en–dash and em—dash and minus − sign"
    clean3 = sanitize_presentation_text(raw3)
    assert "0.5-2%" in clean3
    assert "en-dash" in clean3
    assert "em-dash" in clean3
    assert "minus - sign" in clean3

    raw4 = "quote ‘single’ and “double”"
    clean4 = sanitize_presentation_text(raw4)
    assert clean4 == 'quote \'single\' and "double"'


def test_extract_clinical_facts_ratios_and_cohort_ages():
    """Verifies extraction of epidemiological ratios, cohort ages, ranges, and percentages in English and Persian."""
    from text_utils import extract_clinical_facts

    en_text = (
        "Permanent adrenal insufficiency: 5 in 10,000 in general population. "
        "Hypothalamic-pituitary origin: 3 in 10,000. Primary: 2 in 10,000. "
        "Exogenous glucocorticoid treatment: 0.5–2% of population. "
        "Prevalence increases with age: 1% of 40-year-olds and 7% of 70-year-olds."
    )
    en_facts = extract_clinical_facts(en_text)
    assert "5 in 10000" in en_facts["ratios"]
    assert "3 in 10000" in en_facts["ratios"]
    assert "2 in 10000" in en_facts["ratios"]
    assert "2%" in en_facts["percentages"]
    assert "1%" in en_facts["percentages"]
    assert "7%" in en_facts["percentages"]
    assert "0.5-2" in en_facts["ranges"]
    assert "40 y/o" in en_facts["cohort_ages"]
    assert "70 y/o" in en_facts["cohort_ages"]

    fa_text = (
        "شیوع نارسایی دائمی آدرنال ۵ در ۱۰،۰۰۰ نفر است. "
        "منشأ هیپوتالاموس-هیپوفیز ۳ در ۱۰،۰۰۰ و اولیه ۲ در ۱۰،۰۰۰ است. "
        "شیوع کورتون اگزوژن ۰.۵ تا ۲ درصد می‌باشد. "
        "۱ درصد افراد ۴۰ ساله و ۷ درصد افراد ۷۰ ساله توده آدرنال دارند."
    )
    fa_facts = extract_clinical_facts(fa_text)
    assert "5 in 10000" in fa_facts["ratios"]
    assert "3 in 10000" in fa_facts["ratios"]
    assert "2 in 10000" in fa_facts["ratios"]
    assert "2%" in fa_facts["percentages"]
    assert "1%" in fa_facts["percentages"]
    assert "7%" in fa_facts["percentages"]
    assert "0.5-2" in fa_facts["ranges"]
    assert "40 y/o" in fa_facts["cohort_ages"]
    assert "70 y/o" in fa_facts["cohort_ages"]


def test_slide_numerical_data_omission_fails_when_statistics_dropped():
    """
    Verifies that when a slide contains critical epidemiological ratios and percentages
    (e.g., Slide 8 with '5 in 10,000' and '0.5-2%'), but the translation omits them into
    loose qualitative descriptions, the SLIDE_NUMERICAL_DATA_OMISSION gate halts with an error.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide_8 = {
        "slide_number": 8,
        "title_raw": "Epidemiology of adrenal insufficiency",
        "text_lines": [
            "Epidemiology of adrenal insufficiency",
            "Permanent adrenal insufficiency: 5 in 10,000 in general population",
            "Hypothalamic-pituitary origin: 3 in 10,000",
            "Primary adrenal insufficiency: 2 in 10,000",
            "Adrenal insufficiency secondary to suppression of HPA axis due to exogenous glucocorticoid treatment is much more common: 0.5-2% of population in developed countries"
        ]
    }

    # Deficient translation that dropped the ratios and percentages
    trans_deficient_8 = {
        "slide_number": 8,
        "title_fa": "اپیدمیولوژی نارسایی آدرنال",
        "title_en": "Epidemiology of adrenal insufficiency",
        "bullets": [
            {
                "lead": "شیوع بیماری:",
                "text": "نارسایی دائمی آدرنال در جمعیت عمومی شایع است."
            },
            {
                "lead": "منشأ بیماری:",
                "text": "منشأ هیپوتالاموس-هیپوفیز شایع‌تر از نارسایی اولیه آدرنال است."
            },
            {
                "lead": "مصرف گلوکوکورتیکوئید:",
                "text": "نارسایی ناشی از مصرف کورتون اگزوژن در کشورهای توسعه‌یافته بسیار شایع‌تر رخ می‌دهد."
            }
        ]
    }

    issues = check_slide_pair(raw_slide_8, trans_deficient_8)
    num_omission_issues = [i for i in issues if i.get("type") == "SLIDE_NUMERICAL_DATA_OMISSION"]
    assert len(num_omission_issues) == 1
    iss = num_omission_issues[0]
    assert iss["severity"] == "error"
    assert "Ratio: 5 in 10000" in iss["omitted_data"]
    assert "Percentage: 2%" in iss["omitted_data"] or "Range: 0.5-2" in iss["omitted_data"]


def test_slide_numerical_data_omission_passes_when_statistics_preserved():
    """
    Verifies that when epidemiological ratios, ranges, and percentages are faithfully
    preserved in Persian translation, the slide passes with 0 SLIDE_NUMERICAL_DATA_OMISSION errors.
    """
    from verify_slide_alignment import check_slide_pair

    raw_slide_8 = {
        "slide_number": 8,
        "title_raw": "Epidemiology of adrenal insufficiency",
        "text_lines": [
            "Epidemiology of adrenal insufficiency",
            "Permanent adrenal insufficiency: 5 in 10,000 in general population",
            "Hypothalamic-pituitary origin: 3 in 10,000",
            "Primary adrenal insufficiency: 2 in 10,000",
            "Adrenal insufficiency secondary to suppression of HPA axis due to exogenous glucocorticoid treatment is much more common: 0.5-2% of population in developed countries"
        ]
    }

    trans_faithful_8 = {
        "slide_number": 8,
        "title_fa": "اپیدمیولوژی نارسایی آدرنال",
        "title_en": "Epidemiology of adrenal insufficiency",
        "bullets": [
            {
                "lead": "شیوع کلی نارسایی دائمی آدرنال:",
                "text": "شیوع نارسایی دائمی و اثبات‌شده آدرنال در جمعیت عمومی ۵ در ۱۰،۰۰۰ نفر (5 in 10,000) است."
            },
            {
                "lead": "منشأ هیپوتالاموس-هیپوفیز در برابر اولیه:",
                "text": "منشأ هیپوتالاموس-هیپوفیز با شیوع ۳ در ۱۰،۰۰۰ نفر (3 in 10,000) شایع‌ترین حالت است؛ در حالی که نارسایی اولیه آدرنال شیوع ۲ در ۱۰،۰۰۰ نفر (2 in 10,000) دارد."
            },
            {
                "lead": "سرکوب محور با کورتون اگزوژن:",
                "text": "نارسایی آدرنال ناشی از سرکوب محور HPA در نتیجه درمان با گلوکوکورتیکوئید اگزوژن بسیار شایع‌تر بوده و در ۰.۵ تا ۲ درصد (0.5–2%) از جمعیت کشورهای توسعه‌یافته رخ می‌دهد."
            }
        ]
    }

    issues = check_slide_pair(raw_slide_8, trans_faithful_8)
    errors = [i for i in issues if i.get("severity") == "error"]
    assert len(errors) == 0, f"Expected 0 errors for faithful Slide 8, got: {errors}"


def test_latex_math_in_slide_pair_verification():
    raw_slide = {
        "slide_number": 9,
        "title": "Adrenal Incidentaloma Management",
        "text_lines": [
            "Adrenal Incidentaloma Criteria",
            "Nodule diameter >= 1.0 cm",
            "Cortisol cut-off >= 1.8 mcg/dL"
        ]
    }
    trans_slide = {
        "slide_number": 9,
        "title_fa": "مدیریت اینسیدنتالوماهای آدرنال",
        "title_en": "Adrenal Incidentaloma Management",
        "bullets": [
            {
                "lead": "معیار سایز ندول:",
                "text": r"بررسی بالینی در ندول با قطر $\ ge   1.0 $ سانتیمتر توصیه می‌شود."
            },
            {
                "lead": "کات‌آف کورتیزول:",
                "text": r"سطح کورتیزول سرم $\ge 1.8\text{ mcg/dL}$ نشان‌دهنده ترشح خودمختار است."
            }
        ]
    }
    issues = check_slide_pair(raw_slide, trans_slide)
    errors = [i for i in issues if i.get("severity") == "error"]
    assert len(errors) == 0, f"Expected 0 errors for LaTeX-sanitized slide pair, got: {errors}"


def test_verify_slide_alignment_flags_excessive_ref_note_proliferation(tmp_path):
    """
    Regression Test (Phase 1 Feedback Loop):
    Verifies that verify_slide_alignment.py emits EXCESSIVE_REF_NOTE_PROLIFERATION
    warning when more than 25% of lectured slides have ref_note boxes.
    """
    import json
    import subprocess
    import sys

    raw_slides = []
    trans_slides = []

    # Generate 10 slides: 8 have long lectures (50+ words)
    long_lecture = (
        "استاد در این بخش به طور کامل و جامع فیزیولوژی و پاتوفیزیولوژی ترشح هورمون‌ها را تشریح کردند و "
        "بر اهمیت تنظیم بازخوردی منفی محور هیپوتالاموس هیپوفیز تاکید نمودند و تمام مکانیزم‌های مرتبط را "
        "با تمام جزییات بالینی و نکات دارویی و عوارض جانبی و کاربردهای تشخیصی آن برای دانشجویان عزیز به تفصیل بیان فرمودند."
    )
    for i in range(1, 11):
        raw_slides.append({
            "slide_number": i,
            "title_raw": f"Endocrine Topic {i}",
            "text_lines": [f"Endocrine physiological concept {i}"],
            "has_tables": False
        })
        # 6 out of 10 slides have ref_note (60% proliferation, exceeding the 25% threshold)
        has_ref = (i <= 6)
        trans_slides.append({
            "slide_number": i,
            "title_fa": f"مبحث غدد {i}",
            "title_en": f"Endocrine Topic {i}",
            "bullets": [
                {"lead": "نکته اصلی", "text": f"مفهوم فیزیولوژی غدد شماره {i} با جزییات بالینی"}
            ],
            "spoken_lecture": long_lecture,
            "ref_note": "شرح تکمیلی بر اساس رفرنس هاریسون جهت بررسی مکانیسم‌های سلولی مرتبط." if has_ref else ""
        })

    raw_path = tmp_path / "raw.json"
    trans_path = tmp_path / "trans.json"
    raw_path.write_text(json.dumps(raw_slides), encoding="utf-8")
    trans_path.write_text(json.dumps(trans_slides), encoding="utf-8")

    diag_file = tmp_path / "slide_alignment_report.json"
    script = os.path.join(SCRIPTS_DIR, "verify_slide_alignment.py")
    res = subprocess.run(
        [
            sys.executable,
            script,
            "--raw",
            str(raw_path),
            "--translated",
            str(trans_path),
            "--diagnostic-json",
            str(diag_file),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8"
    )
    assert diag_file.exists()
    diag = json.loads(diag_file.read_text(encoding="utf-8"))
    warn_types = [w.get("warning_type") for w in diag.get("warnings", [])]

    assert "EXCESSIVE_REF_NOTE_PROLIFERATION" in warn_types, (
        f"Expected EXCESSIVE_REF_NOTE_PROLIFERATION warning in {warn_types}"
    )


def test_unprocessed_english_glossary_violation_triggers(tmp_path):
    import json, subprocess
    raw_slides = [{
        "slide_number": 1,
        "title": "Peptic Ulcer Disease",
        "text_lines": ["Define: Mucosal defect in stomach or duodenum", "Older age, smoking"],
        "has_tables": False
    }]
    trans_slides = [{
        "slide_number": 1,
        "title_fa": "بیماری پپتیک اولسر",
        "title_en": "Peptic Ulcer Disease",
        "bullets": [
            {"lead": "تعریف (Define)", "text": "نقص مخاطی (Mucosal defect) در معده یا دوازدهه (Stomach or duodenum)"},
            {"lead": "عوامل خطر", "text": "سن بالا (Older age) و مصرف دخانیات (Smoking)"}
        ],
        "spoken_lecture": "استاد درباره بیماری پپتیک اولسر و آسیب مخاطی معده توضیح داد."
    }]
    raw_path = tmp_path / "raw.json"
    trans_path = tmp_path / "trans.json"
    raw_path.write_text(json.dumps(raw_slides), encoding="utf-8")
    trans_path.write_text(json.dumps(trans_slides), encoding="utf-8")

    diag_file = tmp_path / "slide_alignment_report.json"
    script = os.path.join(SCRIPTS_DIR, "verify_slide_alignment.py")
    res = subprocess.run(
        [
            sys.executable,
            script,
            "--raw",
            str(raw_path),
            "--translated",
            str(trans_path),
            "--diagnostic-json",
            str(diag_file),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8"
    )
    assert res.returncode != 0
    diag = json.loads(diag_file.read_text(encoding="utf-8"))
    err_types = [e.get("error_type") for e in diag.get("errors", [])]
    assert "UNPROCESSED_ENGLISH_GLOSSARY_VIOLATION" in err_types


def test_allowed_parenthetical_acronyms_pass(tmp_path):
    import json, subprocess
    raw_slides = [{
        "slide_number": 1,
        "title": "PUD Management",
        "text_lines": ["First line therapy: PPI and antibiotics for H. pylori eradication", "Dose: 20 mg Omeprazole"],
        "has_tables": False
    }]
    trans_slides = [{
        "slide_number": 1,
        "title_fa": "درمان بیماری پپتیک اولسر",
        "title_en": "PUD Management",
        "bullets": [
            {"lead": "درمان خط اول", "text": "استفاده از مهارکننده‌های پمپ پروتون (PPI) و آنتی‌بیوتیک‌ها برای ریشه‌کنی (H. pylori)"},
            {"lead": "دوز دارویی", "text": "تجویز امپرازول (20 mg) به صورت روزانه"}
        ],
        "spoken_lecture": "استاد درباره پروتکل استاندارد درمان و ریشه‌کنی اچ پیلوری توضیح دادند."
    }]
    raw_path = tmp_path / "raw.json"
    trans_path = tmp_path / "trans.json"
    raw_path.write_text(json.dumps(raw_slides), encoding="utf-8")
    trans_path.write_text(json.dumps(trans_slides), encoding="utf-8")

    diag_file = tmp_path / "slide_alignment_report.json"
    script = os.path.join(SCRIPTS_DIR, "verify_slide_alignment.py")
    res = subprocess.run(
        [
            sys.executable,
            script,
            "--raw",
            str(raw_path),
            "--translated",
            str(trans_path),
            "--diagnostic-json",
            str(diag_file),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8"
    )
    diag = json.loads(diag_file.read_text(encoding="utf-8"))
    err_types = [e.get("error_type") for e in diag.get("errors", [])]
    assert "UNPROCESSED_ENGLISH_GLOSSARY_VIOLATION" not in err_types


def test_custom_page_setup_applied_to_docx(tmp_path):
    import docx
    from create_slide_pamphlet import apply_custom_page_setup

    doc = docx.Document()
    sec = doc.sections[0]
    apply_custom_page_setup(sec, enable_border=True)

    # 1. Page Size (A4: 8.27 x 11.69 inches)
    assert abs(sec.page_width.inches - 8.27) < 0.05
    assert abs(sec.page_height.inches - 11.69) < 0.05

    # 2. Narrow Margins (0.5 inch / 720 dxa)
    assert abs(sec.top_margin.inches - 0.5) < 0.01
    assert abs(sec.bottom_margin.inches - 0.5) < 0.01
    assert abs(sec.left_margin.inches - 0.5) < 0.01
    assert abs(sec.right_margin.inches - 0.5) < 0.01

    # 3. Decorative Border (twistedLines2)
    xml_str = sec._sectPr.xml
    assert "twistedLines2" in xml_str


def test_extract_start_timestamp_formats():
    """Verifies extract_start_timestamp correctly extracts start time across various formats."""
    from text_utils import extract_start_timestamp

    assert extract_start_timestamp("04:30 - 07:45") == "04:30"
    assert extract_start_timestamp("04:30 – 07:45") == "04:30"
    assert extract_start_timestamp("04:30 — 07:45") == "04:30"
    assert extract_start_timestamp("04:30 الی 07:45") == "04:30"
    assert extract_start_timestamp("04:30 تا 07:45") == "04:30"
    assert extract_start_timestamp("04:30 to 07:45") == "04:30"
    assert extract_start_timestamp("04:30") == "04:30"
    assert extract_start_timestamp("[04:30 - 07:45]") == "04:30"
    assert extract_start_timestamp("دقیقه 04:30") == "04:30"
    assert extract_start_timestamp("۰۴:۳۰ - ۰۷:۴۵") == "04:30"
    assert extract_start_timestamp("1:04:30 - 1:07:45") == "1:04:30"
    assert extract_start_timestamp(["04:30", "07:45"]) == "04:30"
    assert extract_start_timestamp(270) == "04:30"
    assert extract_start_timestamp("") is None
    assert extract_start_timestamp(None) is None


def test_concise_timestamp_in_slide_box_and_headings(tmp_path):
    """Verifies that create_slide_pamphlet renders [⏱️04:30] instead of verbose ranges."""
    import docx
    import json
    import re
    from create_slide_pamphlet import build_pamphlet_from_json
    from text_utils import parse_time_to_seconds

    trans_json = tmp_path / "translated_slides.json"
    out_docx = tmp_path / "pamphlet.docx"

    slides = [
        {
            "slide_number": 1,
            "title_en": "Peptic Ulcer Disease Overview",
            "title_fa": "مبانی بیماری اولسر پپتیک",
            "section_title": "مبانی بیماری اولسر پپتیک",
            "content_en": ["Definition: Mucosal defect", "Major causes: H. pylori, NSAIDs"],
            "content_fa": ["تعریف: نقص مخاطی معده یا دوازدهه", "علل اصلی: هلیکوباکتر پیلوری، داروهای ضدالتهاب غیراستروئیدی"],
            "spoken_lecture": "استاد نعیمی در این بخش فرمودند که زخم پپتیک یک نقص مخاطی با عمق مشخص است.",
            "audio_time": "04:30 - 07:45",
            "audio_time_range": "04:30 - 07:45"
        }
    ]
    trans_json.write_text(json.dumps(slides, ensure_ascii=False), encoding="utf-8")

    build_pamphlet_from_json(str(trans_json), str(out_docx), title="جزوه گوارش")
    doc = docx.Document(str(out_docx))

    all_text = " ".join(p.text for p in doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            for c in row.cells:
                all_text += " " + c.text

    assert "[⏱️04:30]" in all_text, f"Concise timestamp [⏱️04:30] missing in docx text: {all_text}"
    assert "زمان تدریس:" not in all_text, "Verbose 'زمان تدریس:' must not be present in docx"
    assert "زمان فایل صوتی: دقیقه" not in all_text, "Verbose 'زمان فایل صوتی: دقیقه' must not be present in docx"

    # Verify that verify_lecture_alignment alignment regex parses the concise timestamp from the generated H1
    h1_paras = [p.text for p in doc.paragraphs if "مبانی بیماری اولسر پپتیک" in p.text and "⏱️" in p.text]
    assert len(h1_paras) >= 1, "Expected H1 paragraph with stopwatch timestamp"
    h1_text = h1_paras[0]
    m = re.search(r'⏱️\s*(?:زمان فایل صوتی:\s*)?(?:دقیقه\s*)?([۰-۹0-9:]+)', h1_text)
    assert m is not None, f"Regex failed to match timestamp in H1: {h1_text}"
    assert m.group(1) == "04:30", f"Expected timestamp 04:30, got {m.group(1)}"
    sec = parse_time_to_seconds(m.group(1))
    assert sec == 270, f"Expected 270 seconds, got {sec}"


def test_clean_lecture_parentheses_anti_glossary():
    """Verifies that clean_lecture_parentheses strips routine dictionary English translations while preserving clinical acronyms."""
    from text_utils import clean_lecture_parentheses

    raw_lecture = (
        "کاردیا (Cardia) و پیلور در این بخش بررسی شد. "
        "خوش‌خیم (Benign) بودن زخم بیمار مبتلا به بیماری پپتیک (PUD) تایید گردید. "
        "بیمار از نفخ (Bloating) و سوءهاضمه (Indigestion) شکایت داشت. "
        "درمان با مهارکننده پمپ پروتون (PPI) با دوز روزانه (bid) و رژیم ضد هلیکوباکتر پیلوری (H. pylori) و قطع مسکن‌ها (NSAIDs) تجویز شد. "
        "آزمایش مدفوع (SAT)، تست تنفسی (UBT) و اندوسکوپی (EGD) انجام گرفت. "
        "معده (Stomach) دچار نقص مخاطی (Mucosal defect) شده بود."
    )

    cleaned = clean_lecture_parentheses(raw_lecture)

    # Disallowed routine English words must be removed
    assert "(Cardia)" not in cleaned
    assert "(Benign)" not in cleaned
    assert "(Bloating)" not in cleaned
    assert "(Indigestion)" not in cleaned
    assert "(Stomach)" not in cleaned
    assert "(Mucosal defect)" not in cleaned

    # Allowed clinical acronyms and standard abbreviations must be preserved
    assert "(PUD)" in cleaned
    assert "(PPI)" in cleaned
    assert "(H. pylori)" in cleaned
    assert "(NSAIDs)" in cleaned
    assert "(SAT)" in cleaned
    assert "(UBT)" in cleaned
    assert "(EGD)" in cleaned
    assert "(bid)" in cleaned


def test_split_structured_lead_detection():
    """Verifies split_structured_lead correctly extracts bold, emoji, numbered, and descriptive leads."""
    from text_utils import split_structured_lead

    # 1. Numbered lead
    l1, b1 = split_structured_lead("۱. سد پیشاپیتلیال: این لایه شامل موکوس و بی‌کربنات است.")
    assert l1 == "۱. سد پیشاپیتلیال:"
    assert b1 == "این لایه شامل موکوس و بی‌کربنات است."

    # 2. Markdown bold lead
    l2, b2 = split_structured_lead("**کیس بالینی:** بیمار ۳۵ ساله مراجعه نموده است.")
    assert l2 == "کیس بالینی:"
    assert b2 == "بیمار ۳۵ ساله مراجعه نموده است."

    # 3. Emoji alert lead
    l3, b3 = split_structured_lead("🚨 علائم هشدار: دیسفاژی پیشرونده نیازمند ارزیابی فوری است.")
    assert l3 == "🚨 علائم هشدار:"
    assert b3 == "دیسفاژی پیشرونده نیازمند ارزیابی فوری است."

    # 4. Short descriptive lead
    l4, b4 = split_structured_lead("علل اصلی زخم پپتیک: عفونت هلیکوباکتر و مصرف مسکن‌ها هستند.")
    assert l4 == "علل اصلی زخم پپتیک:"
    assert b4 == "عفونت هلیکوباکتر و مصرف مسکن‌ها هستند."

    # 5. Plain continuous prose (no lead)
    l5, b5 = split_structured_lead("استاد در تشریح این مبحث فرمودند که بیماری پپتیک بسیار شایع است.")
    assert l5 == ""
    assert b5 == "استاد در تشریح این مبحث فرمودند که بیماری پپتیک بسیار شایع است."


def test_spoken_lecture_emerald_lead_and_antiglossary_rendering(tmp_path):
    """Verifies create_slide_pamphlet renders Track 1 leads in emerald green #1E8449 and filters routine glossary parentheses."""
    import docx
    import json
    from create_slide_pamphlet import build_pamphlet_from_json

    trans_json = tmp_path / "translated_slides.json"
    out_docx = tmp_path / "pamphlet.docx"

    slides = [
        {
            "slide_number": 1,
            "title_en": "Peptic Ulcer Pathophysiology",
            "title_fa": "فیزیوپاتولوژی زخم پپتیک",
            "section_title": "فیزیوپاتولوژی زخم پپتیک",
            "content_en": ["Mucosal defense mechanisms", "Gastric and duodenal ulcers"],
            "content_fa": ["مکانیسم‌های دفاع مخاطی", "زخم‌های معده و دوازدهه"],
            "spoken_lecture": (
                "استاد در ابتدای تدریس اشاره فرمودند که کاردیا (Cardia) و معده (Stomach) دارای سدهای دفاعی هستند.\n\n"
                "۱. سد پیشاپیتلیال: این لایه شامل ترشح موکوس و بی‌کربنات است و بیماران مبتلا به اولسر (PUD) در این بخش دچار نقص می‌شوند.\n\n"
                "🚨 علائم هشدار: کاهش وزن غیرقابل توجیه و استفراغ مکرر از موارد نیازمند بررسی سریع با اندوسکوپی (EGD) هستند."
            ),
            "audio_time": "05:15"
        }
    ]
    trans_json.write_text(json.dumps(slides, ensure_ascii=False), encoding="utf-8")

    build_pamphlet_from_json(str(trans_json), str(out_docx), title="جزوه گوارش")
    doc = docx.Document(str(out_docx))

    all_text = " ".join(p.text for p in doc.paragraphs)

    # 1. Anti-glossary check
    assert "(Cardia)" not in all_text, "Routine English glossary '(Cardia)' must be stripped"
    assert "(Stomach)" not in all_text, "Routine English glossary '(Stomach)' must be stripped"
    assert "(PUD)" in all_text, "Clinical acronym '(PUD)' must be preserved"
    assert "(EGD)" in all_text, "Clinical acronym '(EGD)' must be preserved"

    # 2. Check Emerald Green (#1E8449 -> 0x1E, 0x84, 0x49) runs
    emerald_runs = []
    for p in doc.paragraphs:
        for r in p.runs:
            if r.font.color and r.font.color.rgb:
                color_hex = str(r.font.color.rgb).upper()
                if color_hex == "1E8449":
                    emerald_runs.append(r.text.strip())

    assert len(emerald_runs) >= 2, f"Expected at least 2 emerald green leads, found: {emerald_runs}"
    assert any("۱. سد پیشاپیتلیال:" in r for r in emerald_runs), f"Missing numbered emerald lead in {emerald_runs}"
    assert any("🚨 علائم هشدار:" in r for r in emerald_runs), f"Missing emoji emerald lead in {emerald_runs}"


def test_liver_substantive_recall_and_anatomy_overlap():
    """
    Regression Test (Session Report Problem 1):
    Verifies that anatomical terms like 'liver' (کبد), 'adult' (بالغ), 'normal' (طبیعی),
    'weighs' (وزن), 'gm' (گرم) are actively evaluated and recall correctly, achieving >= 50%
    substantive recall without triggering SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY.
    """
    from text_utils import extract_tokens, evaluate_concept_overlap
    from verify_slide_alignment import check_slide_pair

    raw_slide = {
        "slide_number": 4,
        "title_raw": "Liver Anatomy and Weight",
        "text_lines": ["The normal adult liver weighs 1400 to 1600 gm"],
        "ocr_text_lines": []
    }

    trans_slide = {
        "slide_number": 4,
        "title_fa": "آناتومی و وزن کبد",
        "title_en": "Liver Anatomy and Weight",
        "bullets": [
            {"lead": "وزن طبیعی:", "text": "وزن کبد در افراد بالغ و طبیعی بین ۱۴۰۰ تا ۱۶۰۰ گرم است."}
        ]
    }

    raw_toks = extract_tokens(raw_slide["text_lines"])
    trans_toks = extract_tokens([b["lead"] + " " + b["text"] for b in trans_slide["bullets"]])
    common = evaluate_concept_overlap(raw_toks, trans_toks, trans_slide["bullets"][0]["text"])

    recall_ratio = len(common) / len(raw_toks)
    assert recall_ratio >= 0.50, f"Expected recall >= 50%, got {recall_ratio:.1%} on raw tokens: {raw_toks}, common: {common}"

    issues = check_slide_pair(raw_slide, trans_slide)
    recall_issues = [i for i in issues if i.get("type") == "SLIDE_SUBSTANTIVE_RECALL_DEFICIENCY"]
    assert len(recall_issues) == 0, f"Unexpected recall deficiency: {recall_issues}"


def test_eponyms_and_serology_allowed_in_parentheses():
    """
    Regression Test (Session Report Problem 1):
    Verifies that anatomical eponyms (Space of Disse, Canal of Hering, Portal vein, Kupffer cells),
    mixed-case serology markers (HBsAg, Anti-HBc, Anti-HBs), and measurement ranges with units (1400-1600 g)
    are permitted inside parentheses without triggering UNPROCESSED_ENGLISH_GLOSSARY_VIOLATION.
    """
    from text_utils import is_allowed_parenthetical
    from verify_slide_alignment import check_slide_pair

    valid_parentheticals = [
        "Portal vein",
        "Space of Disse",
        "Canal of Hering",
        "Kupffer cells",
        "HBsAg",
        "Anti-HBc",
        "Anti-HBs",
        "HBeAg",
        "Anti-HCV",
        "1400-1600 g",
        "1400 to 1600 gm",
        "1400-1600 gm"
    ]

    for p in valid_parentheticals:
        assert is_allowed_parenthetical(p), f"is_allowed_parenthetical failed for valid term: '{p}'"

    raw_slide = {
        "slide_number": 15,
        "title_raw": "Hepatic Microcirculation and Viral Serology",
        "text_lines": [
            "Blood enters via Portal vein and hepatic artery",
            "Exchange occurs in Space of Disse and Canal of Hering",
            "Kupffer cells clear antigens",
            "Serologic evaluation includes HBsAg and Anti-HBc"
        ],
        "ocr_text_lines": []
    }

    trans_slide = {
        "slide_number": 15,
        "title_fa": "میکروسیرکولاسیون کبدی و سرولوژی ویروسی",
        "title_en": "Hepatic Microcirculation and Viral Serology",
        "bullets": [
            {"lead": "خونرسانی پورت:", "text": "خون از طریق ورید پورت (Portal vein) و شریان کبدی وارد کبد می‌شود."},
            {"lead": "فضای دیس و هرینگ:", "text": "تبادلات سلولی در فضای دیس (Space of Disse) و کانال هرینگ (Canal of Hering) انجام می‌گیرد."},
            {"lead": "سلول‌های کوپفر:", "text": "سلول‌های کوپفر (Kupffer cells) وظیفه پاکسازی آنتی‌ژن‌ها را بر عهده دارند."},
            {"lead": "نشانگرهای هپاتیت:", "text": "ارزیابی سرولوژیک شامل آنتی‌ژن سطحی (HBsAg) و آنتی‌بادی هسته (Anti-HBc) است."}
        ]
    }

    issues = check_slide_pair(raw_slide, trans_slide)
    glossary_violations = [i for i in issues if i.get("type") == "UNPROCESSED_ENGLISH_GLOSSARY_VIOLATION"]
    assert len(glossary_violations) == 0, f"Unexpected glossary violations: {glossary_violations}"


def test_single_bullet_text_slide_suppresses_full_screenshot(tmp_path):
    """
    Regression Test (Session Report Problem 2):
    Verifies that a text slide with only 1 bullet (num_bullets == 1) does NOT embed
    the full-page slide screenshot, ensuring pure text slides remain screenshot-free.
    """
    import docx
    import json
    from create_slide_pamphlet import build_pamphlet_from_json

    img_dir = tmp_path / "slide_images"
    img_dir.mkdir()
    # Create dummy full slide screenshot: slide_04.png
    from PIL import Image
    im = Image.new("RGB", (200, 150), color="white")
    im.save(str(img_dir / "slide_04.png"))

    raw_path = tmp_path / "raw_slides.json"
    trans_path = tmp_path / "translated_slides.json"
    out_docx = tmp_path / "pamphlet.docx"

    raw_slides = [
        {
            "slide_number": 4,
            "title_raw": "Liver Weight",
            "text_lines": ["The normal adult liver weighs 1400 to 1600 gm"],
            "has_tables": False,
            "has_charts": False,
            "is_pure_visual": False
        }
    ]
    raw_path.write_text(json.dumps(raw_slides, ensure_ascii=False), encoding="utf-8")

    trans_slides = [
        {
            "slide_number": 4,
            "title_en": "Liver Weight",
            "title_fa": "وزن طبیعی کبد",
            "bullets": [
                {"lead": "وزن کبد:", "text": "وزن کبد در افراد بالغ طبیعی بین ۱۴۰۰ تا ۱۶۰۰ گرم است."}
            ],
            "has_tables": False,
            "has_charts": False,
            "is_pure_visual": False
        }
    ]
    trans_path.write_text(json.dumps(trans_slides, ensure_ascii=False), encoding="utf-8")

    build_pamphlet_from_json(
        str(trans_path),
        str(out_docx),
        title="پاتولوژی کبد",
        img_dir=str(img_dir),
        raw_slides_path=str(raw_path)
    )

    doc = docx.Document(str(out_docx))
    # Check that NO inline shapes / pictures are embedded in the slide table cell
    tbl = doc.tables[0]
    cell1 = tbl.cell(1, 0)
    xml_cell = cell1._tc.xml
    assert "<w:drawing" not in xml_cell, "Single-bullet text slide must NOT embed full-page slide screenshot!"


def test_subtractive_synthesis_slide_first_rendering_and_silent_suppression(tmp_path):
    """
    Regression Test (v5.10.0 Architecture):
    Verifies that Track 2 (Slide Box table) is rendered FIRST, followed by Track 1 (Spoken Lecture),
    and that a slide with empty spoken_lecture has Track 1 silently suppressed.
    """
    import docx
    import json
    from create_slide_pamphlet import build_pamphlet_from_json

    out_docx = tmp_path / "slide_first.docx"
    trans_json = tmp_path / "translated_slides.json"

    slides = [
        {
            "slide_number": 1,
            "title_fa": "اسلاید اول با توضیح",
            "title_en": "First Slide With Lecture",
            "audio_time": "02:15",
            "bullets": [
                {"lead": "نکته اسلاید:", "text": "متن بالت اسلاید اول"}
            ],
            "spoken_lecture": "توضیح اختصاصی استاد برای اسلاید اول."
        },
        {
            "slide_number": 2,
            "title_fa": "اسلاید دوم بدون توضیح (روخوانی)",
            "title_en": "Second Slide Slide-Reading Only",
            "audio_time": "04:30",
            "bullets": [
                {"lead": "نکته اسلاید ۲:", "text": "متن بالت اسلاید دوم که استاد فقط روخوانی کرد"}
            ],
            "spoken_lecture": ""
        }
    ]
    trans_json.write_text(json.dumps(slides, ensure_ascii=False), encoding="utf-8")

    build_pamphlet_from_json(str(trans_json), str(out_docx), title="تست جانمایی اسلاید اول")

    doc = docx.Document(str(out_docx))
    
    # 1. Slide 1 must have Table (Track 2) rendered before the lecture paragraph
    # Inspect document body elements in document order
    body_elements = []
    for child in doc.element.body:
        tag = child.tag.split("}")[-1]
        if tag == "tbl":
            body_elements.append("tbl")
        elif tag == "p":
            text = child.text or ""
            if "توضیحات و نکات بالینی استاد:" in text or "توضیحات استاد:" in text:
                body_elements.append("lecture_header")

    # Table 0 is TOC table or slide table. Find first 'tbl' then 'lecture_header'
    tbl_idx = body_elements.index("tbl")
    lec_idx = body_elements.index("lecture_header")
    assert tbl_idx < lec_idx, f"Slide table (idx {tbl_idx}) MUST precede lecture header (idx {lec_idx}) in document order!"

    # 2. Slide 2 has empty spoken_lecture -> Exactly 1 lecture_header in entire document
    lecture_headers = [e for e in body_elements if e == "lecture_header"]
    assert len(lecture_headers) == 1, f"Expected exactly 1 lecture header (Slide 2 silently suppressed), got {len(lecture_headers)}"

    # 3. Header styling and timestamp placement: Title in emerald green, followed by timestamp after colon in deep orange
    lec_p = [p for p in doc.paragraphs if "توضیحات و نکات بالینی استاد:" in (p.text or "") or "توضیحات استاد:" in (p.text or "")][0]
    assert "🎙️ توضیحات و نکات بالینی استاد:" in lec_p.runs[0].text or "🎙️ توضیحات استاد:" in lec_p.runs[0].text
    assert lec_p.runs[0].font.color.rgb == docx.shared.RGBColor(0x1E, 0x84, 0x49), "Title must be emerald green #1E8449"
    assert "[⏱️02:15]" in lec_p.runs[1].text
    assert lec_p.runs[1].font.color.rgb == docx.shared.RGBColor(0xD3, 0x54, 0x00), "Timestamp must be deep orange #D35400"


def test_egm_conceptual_union_coverage_gate_passes_concise_lecture():
    """
    Regression Test (v5.10.0 Architecture):
    Verifies that evaluate_word_ratio_gate passes when union concept recall >= 75%
    even if the spoken lecture word count is low (e.g. 20% of audio words).
    """
    from verify_lecture_alignment import evaluate_word_ratio_gate

    # Lecture words = 200, Audio words = 1000 (Ratio = 20%, below legacy 50% threshold)
    # But Union Concept Recall = 82% (Slide covered 62% + Lecture covered 20%)
    passed, ratio, diag = evaluate_word_ratio_gate(
        total_lecture_words=200,
        total_trans_words=1000,
        threshold=0.50,
        union_recall_rate=0.82,
        union_threshold=0.75
    )
    assert passed is True, "EGM Conceptual Union Gate MUST pass when union recall >= 75% even with low word ratio!"
    assert diag is None


def test_egm_subtractive_slide_reading_subsumed_pass():
    """
    Regression Test (v5.10.0 Architecture):
    Verifies that a voiced slide where the professor read the slide bullets verbatim
    and spoken_lecture is empty passes grounding without raising SLIDE_SPOKEN_LECTURE_EMPTY.
    """
    from verify_lecture_alignment import evaluate_slide_level_grounding

    chunks = [
        {
            "start_sec": 0,
            "end_sec": 45,
            "text": "The normal adult liver weighs 1400 to 1600 grams."
        }
    ]
    slides = [
        {
            "slide_number": 1,
            "title_fa": "آناتومی کبد",
            "title_en": "Liver Anatomy",
            "audio_time_range": "00:00 - 00:45",
            "bullets": [
                {"lead": "وزن طبیعی:", "text": "وزن کبد در افراد بالغ طبیعی بین ۱۴۰۰ تا ۱۶۰۰ گرم است."}
            ],
            "spoken_lecture": ""  # Subtractive synthesis: slide reading pruned!
        }
    ]

    issues, stats = evaluate_slide_level_grounding(slides, chunks)
    empty_issues = [i for i in issues if i.get("type") == "SLIDE_SPOKEN_LECTURE_EMPTY"]
    assert len(empty_issues) == 0, f"Subsumed slide reading must NOT raise SLIDE_SPOKEN_LECTURE_EMPTY: {empty_issues}"


def test_prune_redundant_slide_reading_removes_reading_and_preserves_pearls():
    """
    Subtractive Spoken Lecture Deduplication Unit Test (v5.10.0):
    Verifies that prune_redundant_slide_reading:
    1. Prunes sentences that merely read aloud or repeat slide bullets.
    2. Strictly preserves novel clinical pearls, structured lead-ins (🚨, ۱.), and drug dosages.
    3. Silently suppresses (returns "") slides where 100% of speech was slide reading.
    """
    from text_utils import prune_redundant_slide_reading

    # Case 1: Slide reading + unique pearl with lead-in
    s1 = {
        "slide_number": 1,
        "title": "پپتیک اولسر",
        "bullets": [
            "نقص در مخاط دستگاه گوارش",
            "امتداد تا لایه زیرمخاطی (ساب‌موکوزا)",
            "شایع‌ترین علت هلیکوباکتر پیلوری"
        ],
        "spoken_lecture": (
            "پپتیک اولسر نقصی در مخاط دستگاه گوارش است که تا لایه زیرمخاطی امتداد دارد. "
            "شایع‌ترین علت آن هم هلیکوباکتر پیلوری است.\n\n"
            "🚨 نکته بالینی: در بیماران مصرف‌کننده آسپرین باید همیشه PPI پروفیلاکسی با دوز ۲۰ میلی‌گرم شروع شود."
        )
    }
    res1 = prune_redundant_slide_reading(s1)
    assert "🚨 نکته بالینی:" in res1, "Clinical alert lead-in MUST be preserved"
    assert "۲۰ میلی‌گرم" in res1 or "20" in res1, "Novel clinical dosage MUST be preserved"
    assert "پپتیک اولسر نقصی در مخاط دستگاه گوارش است" not in res1, "Verbatim slide reading MUST be pruned"

    # Case 2: 100% slide reading -> Silent Suppression
    s2 = {
        "slide_number": 2,
        "title": "پپتیک اولسر",
        "bullets": [
            "نقص در مخاط دستگاه گوارش",
            "امتداد تا لایه زیرمخاطی (ساب‌موکوزا)"
        ],
        "spoken_lecture": "پپتیک اولسر نقصی در مخاط دستگاه گوارش است که تا زیرمخاط امتداد می‌یابد."
    }
    res2 = prune_redundant_slide_reading(s2)
    assert res2 == "", f"Expected empty string for silent suppression, got: {res2!r}"

    # Case 3: Structured numbered items where item 1 is slide reading, item 2 is clinical pearl
    s3 = {
        "slide_number": 3,
        "title": "هپاتیت مزمن",
        "bullets": ["التهاب فضای پورت با ارتشاح لنفوسیت‌ها"],
        "spoken_lecture": (
            "۱. التهاب پورت: فضای پورت با ارتشاح لنفوسیت‌ها درگیر می‌شود.\n\n"
            "۲. نکته تشخیصی: وجود گراند گلاس در سیتوپلاسم هپاتوسیت‌ها نشانه اختصاصی HBsAg است."
        )
    }
    res3 = prune_redundant_slide_reading(s3)
    assert "۲. نکته تشخیصی:" in res3, "Novel numbered point MUST be preserved"
    assert "۱. التهاب پورت:" not in res3, "Redundant numbered slide reading MUST be pruned"

