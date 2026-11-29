---
name: medical-lecture-transcriber
description: >-
  Publication-grade Persian medical study guide and lecture transcription workflow (v5.14.0).
  Synthesizes university medical audio lectures and PPTX/PDF slides via parallel multi-agent
  map-reduce orchestration, strict closed-world zero-hallucination gates, subtractive slide-first
  synthesis, native table reproduction, and A4 RTL Word (.docx) compilation.
---

# Medical Lecture Transcriber (v5.14.0)

> Deep architectural history, XML palette tables, and legacy reference: see [docs/TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md).

---

## 1. Parallel Multi-Agent Execution & Pipeline CLI

**MANDATORY:** Any session with `> 12` slides or `> 2` audio chunks MUST run via Three-Tier Parallel Orchestration (never sequentially in the main session):

1. **Extract & Chunk:**
   ```bash
   uv run python scripts/run_pipeline.py extract --slides <slides.pptx|pdf> --out-json raw_slides.json --img-dir slide_images
   # For lectures > 45 min, use --chunk-len 720 (12 min, 32kHz/32kbps mono)
   uv run python scripts/run_pipeline.py chunk --audio <lecture.m4a|mp3> --output-dir chunks --chunk-len 720 --bitrate 32k
   ```
2. **Tier 1 — Audio Transcription (`transcribe_chunks.py` preferred):**
   - If `GEMINI_API_KEY` or `GOOGLE_API_KEY` is set, run `uv run python scripts/run_pipeline.py transcribe --manifest chunks_manifest.json --output-dir transcripts` (10–20x cheaper with Flash; exits `1` if any chunk fails).
   - Otherwise, dispatch parallel `self` subagents using `audio_transcription_groups` from `batches/batches_manifest.json` (see Section 4).
3. **Partition (with Deterministic Transcript Routing & Balanced Batches):**
   ```bash
   uv run python scripts/run_pipeline.py partition --raw raw_slides.json --batches-dir batches --batch-size 12 --halo-size 1 --img-dir slide_images --chunks-manifest chunks_manifest.json --transcripts-dir transcripts
   ```
4. **Tier 2 — Parallel Slide Synthesis Subagents:**
   - Launch one `self` subagent per batch (`batches/batch_XX_YY_raw.json`).
   - Each subagent MUST read **only** its `assigned_transcripts` (using `global_start_sec` for continuous global timestamps), call `view_file` **only** on `mandatory_vision_slides`, write **only** to `batches/translated_batch_XX_YY.json`, and run local validation before finishing:
     ```bash
     uv run python scripts/run_pipeline.py validate-shard --raw-batch batches/batch_XX_YY_raw.json --shard batches/translated_batch_XX_YY.json
     ```
5. **Merge, Verify, QA Critic & Build:**
   ```bash
   uv run python scripts/run_pipeline.py merge-batches --batches-dir batches --raw raw_slides.json --output translated_slides.json --ref-book "<BookName>"
   uv run python scripts/run_pipeline.py verify-slides --raw raw_slides.json --translated translated_slides.json --img-dir slide_images
   uv run python scripts/run_pipeline.py verify-lecture --docx <pamphlet.docx> --translated translated_slides.json --transcripts-dir transcripts
   uv run python scripts/run_pipeline.py qa-check --raw raw_slides.json --translated translated_slides.json --batches-dir batches
   # Invoke Tier 3 QA Critic Subagent on batches/qa_target_dossier.json -> qa_audit_report.json
   uv run python scripts/run_pipeline.py build --translated translated_slides.json --raw raw_slides.json --img-dir slide_images --out <pamphlet.docx> --ref-book "<BookName>"
   uv run python scripts/run_pipeline.py publish --translated translated_slides.json --raw raw_slides.json --img-dir slide_images --out <pamphlet.docx> --ref-book "<BookName>"
   ```

---

## 2. `translated_slides.json` Schema Contract

Required keys per slide: `slide_number` (`int`), `title_fa` (`str`), `bullets` (`list`).
Optional keys (may be **omitted** in sparse batch shards when empty/false — `merge-batches` fills defaults): `title_en`, `section_title`, `audio_time_range`, `spoken_lecture`, `ref_note`, `needs_reference_expansion`, `table_data`, `qa_list`, `cross_references`, `parent_lecture_slide`, `is_ceremonial`, `is_skipped`.

- **Standard Bullet Slide:**
  `{"slide_number": 4, "section_title": "بیماری‌های تیروئید", "title_fa": "کم‌کاری تیروئید", "audio_time_range": "08:15 - 11:40", "bullets": [{"lead": "تشخیص:", "text": "سطح TSH > 4.5 mIU/L همراه با Free T4 پایین"}], "spoken_lecture": "🚨 نکته بالینی: در سالمندان دوز شروع لووتیروکسین باید ۲۵ میکروگرم باشد."}`
- **Table / Banner Slide (`table_data`):**
  `{"slide_number": 7, "title_fa": "طبقه‌بندی زخم‌ها", "bullets": [], "table_data": {"headers": ["تیپ", "ویژگی"], "rows": [{"type": "banner", "text": "زخم‌های معده"}, ["تیپ ۱", "انحنای کوچک معده"]]}}`
- **Ceremonial / Skipped Slide:**
  Ceremonial: `{"slide_number": 1, "title_fa": "بسم‌الله الرحمن الرحیم", "bullets": [], "is_ceremonial": true}`
  Unvoiced/Skipped: `{"slide_number": 18, "title_fa": "جمع‌بندی", "bullets": [{"lead": "نکته:", "text": "..."}], "is_skipped": true, "ref_note": "شرح مختصر رفرنس (۱۵ تا ۳۰ کلمه)"}`

---

## 3. The 14 Mandatory Synthesis Rules

1. **Batch Isolation:** Translate only `expected_slide_numbers`; read only `assigned_transcripts`; never edit `translated_slides.json` directly.
2. **Read-Only Context Halo:** Use `halo_prev`/`halo_next` only to detect `parent_lecture_slide` clusters; never output halo slides.
3. **Vision & Tables:** Inspect only `mandatory_vision_slides` (`view_file`); populate exact cell-by-cell `table_data` for `mandatory_table_slides`.
4. **Unicode Math & Inequalities:** Use direct Unicode (`≥`, `≤`, `±`, `×`, `°`, `µ`, `→`); NEVER LaTeX (`$...$`, `\ge`) and NEVER flip `<` / `>` polarity.
5. **Reference Note Discipline:** Use `ref_note` only on skipped/unvoiced or sparse (`< 50` words) slides; if a lectured slide omitted a key formula/pathway, set `"needs_reference_expansion": true`.
6. **Lecture Termination Guard:** If lecture ends early at slide `K`, all slides `K+1..N` MUST have `"is_skipped": true`, `"spoken_lecture": ""`, and textbook `ref_note`.
7. **Continuous Global Timestamps:** Add `global_start_sec` from `assigned_transcripts`; `audio_time_range` MUST advance monotonically (never reset to `00:00`).
8. **Slide 1 TOC Coverage:** Slide 1 MUST include a descriptive `section_title`.
9. **Track 2 Slide Box Fidelity:** `bullets` MUST be a strict 1:1 translation of raw slide lines; NEVER leak `spoken_lecture` audio or external memory into `bullets`.
10. **Direct Pamphlet Voice (Track 1):** Zero occurrences of `'استاد'`, zero colloquial fillers, zero routine English word parentheses (only valid clinical acronyms/eponyms/units allowed).
11. **Subtractive Synthesis (Track 1):** Omit slide-reading paraphrases from `spoken_lecture`; keep only unique verbal pearls, caveats, dosages, and alerts (set `""` if none).
12. **Closed-World Audio Grounding:** Every drug, dosage, lab value, and mechanism in `spoken_lecture` MUST come from the matched audio transcripts (zero parametric hallucination).
13. **Table Authenticity:** Populate `table_data` ONLY when the raw slide has a native or image table; never fabricate synthetic tables.
14. **Visual/Schematic Series:** Diagram/animation slides with 0 bullets MUST explain the spoken or objective OCR mechanism in `spoken_lecture`.

---

## 4. Audio Transcriber & Risk-Based QA Critic Protocols

### Audio Transcriber (Fallback when `GEMINI_API_KEY` is absent)
- Dispatch lightweight `self` subagents per `audio_transcription_groups`.
- Prompt: *"Transcribe the assigned audio chunks verbatim in Persian with exact English medical terms (e.g. TSH, PPI, Incidentaloma). Never summarize. Insert `[MM:SS]` at the start of each paragraph every 60 seconds and on topic shifts. Prepend `[HH:MM:SS - HH:MM:SS]` header and save to `transcripts/partXX.txt`."*

### Risk-Based QA Critic (Tier 3)
- Run `verify-slides` and `qa-check` **before** invoking QA Critic.
- Instruct QA Critic to read **ONLY** `batches/qa_target_dossier.json` (`focused_audit_packets`: gate-flagged slides, `high_risk_vision_targets`, `clinical_fact_audit_slides`, `batch_boundary_pairs`, and `spot_check_sample`) — NEVER load full `raw_slides.json` or `translated_slides.json`.
- Call `view_file` exclusively on `high_risk_vision_targets` and write `qa_audit_report.json` (`status: "PASSED"` or `"NEEDS_FIXES"`).

---

## 5. Final Delivery Checklist

- [ ] `uv run python scripts/run_pipeline.py verify-slides` & `verify-lecture` pass with zero hard errors.
- [ ] `qa_audit_report.json` reports `"status": "PASSED"`.
- [ ] Compiled `.docx` uses A4 Narrow layout, Dubai font, slide-first visual flow, and zero raw LaTeX/placeholder leaks.
