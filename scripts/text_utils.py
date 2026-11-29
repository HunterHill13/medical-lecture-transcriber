#!/usr/bin/env python3
"""
text_utils.py: Centralized Text Normalization, Tokenization, and Time Utilities.
Provides single-source-of-truth normalization for Persian/Arabic text,
medical token extraction, timestamp conversion with full Arabic/Persian digit support,
and ceremonial slide detection.
"""

import re
from typing import Set, Union, List, Optional, Any

# Pre-compiled digit translation tables
COMBINED_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
ARABIC_DIGITS = COMBINED_DIGITS
PERSIAN_DIGITS = COMBINED_DIGITS

# Character replacements for display normalization (preserves correct Persian spelling and orthography)
DISPLAY_CHAR_REPLACEMENTS = {
    'ك': 'ک',
    'ي': 'ی',
    'ة': 'ه',
    '\u200c': ' ',  # Zero-width non-joiner
    '\u200b': '',   # Zero-width space
}

# Character replacements for matching / lexical comparison
MATCHING_CHAR_REPLACEMENTS = {
    'ك': 'ک',
    'ي': 'ی',
    'ة': 'ه',
    'أ': 'ا',
    'إ': 'ا',
    'آ': 'ا',
    'ؤ': 'و',
    'ئ': 'ی',
    '\u200c': ' ',
    '\u200b': '',
}

CHAR_REPLACEMENTS = MATCHING_CHAR_REPLACEMENTS

STOPWORDS = {
    # English stopwords
    "the", "and", "for", "with", "from", "that", "this", "are", "type", "page",
    "slide", "their", "have", "each", "also", "been", "into", "over", "such",
    "by", "of", "in", "to", "at", "an", "a", "or", "as", "is", "it", "its", "on", "was", "be",
    # Persian standard stopwords
    "این", "است", "های", "برای", "که", "شد", "می", "در", "با", "از", "تا", "به", "یک",
    "رو", "هم", "دارد", "دارند", "کنند", "شود", "و", "یا", "بود", "بوده", "گفتیم", "کرد",
    "کند", "شده", "باشد", "باشند", "باید", "شما", "ببینید", "خیلی", "یعنی", "اینجا", "آنها",
    "اسلاید", "صفحه", "مبحث", "درس", "جلسه", "دکتر", "استاد",
    # Persian conversational stopwords & verbal auxiliaries
    "بشه", "باشه", "بره", "برم", "بشن", "باشن", "بودن", "بشیم", "باشیم", "باشید",
    "بکنم", "بکنن", "بکنه", "بکنید", "بکنیم", "بگردید", "بیاد", "بیارید", "بیاین",
    "اینو", "اون", "اونا", "اینا", "اینم", "اینایی", "انها", "اینها",
    "میشه", "میشن", "میکنن", "میکنم", "میکنیم", "میکنه", "میکشن", "میریم", "میاد", "میره",
    "اصطلاح", "اصلا", "اصولا", "البته", "افتاده", "اومده", "اورده", "اوردید", "اولش", "بعدش", "بعدا", "بعدی", "بقیه",
    "باهاش", "بهش", "بهتون", "بهشون", "بهتره",
    "بتونن", "بتونید", "بتونیم", "بتونه",
    "بدونید", "بخونید", "بدیم", "بذاره", "بذاریم", "بذارید",
    "هست", "هستش", "هستن", "نیست", "نیستن", "نیستش", "چیز", "چیزی",
    "طوری", "ترتیب", "موقع", "داره", "دارم", "داریم", "طریق", "مربوط", "مربوطه", "سایر", "مابقی",
    "همین", "همون", "همینطور", "دوباره", "تقریبا", "مثلا", "حالا", "کلا", "اپروچش", "اپروچ", "بالاست", "بالایی",
    "بیمارتون", "توی", "تونید", "بیس", "بگم", "خوام", "دربیاریم", "دیدید", "دونیم", "فرستنش", "قضیه", "هاست",
    "دادم", "دادید", "دارن", "ندارن", "داشتن", "دیدن", "دیدم", "دیدند", "دیگه", "راحت", "رسیم", "رسیدیم",
    "رشته", "رفته", "رفتید", "روتین", "رید", "سازشون", "شرایط", "شون", "صحبت", "طور", "عملا", "عین", "غلطی",
    "غیره", "فقط", "قبل", "قدم", "قسمتی", "لازم", "لحاظ", "لیست", "مثل", "مسیری", "مشخص", "مشکل", "معاینات",
    "مقدمات", "ممکنه", "منشاش", "مهمه", "مواردی", "نام", "نداریم", "نرمال", "نهایت", "نوعی", "نگه", "هایی",
    "هستیم", "همدیگه", "همه", "وقتی", "ولی", "چرا", "چون", "کار", "کامل", "کاملی", "کرات", "کردید", "کنار",
    "کنم", "کنه", "کنید", "کنیم", "گرفتید", "گفتم", "گونه", "گیری", "تمام", "انواع", "اقسام", "خاصی", "حالی",
    "حالتی", "حتما", "حفظ", "خسته", "خصوصیتی", "خوب", "بیشترین", "دستوری", "دچار", "دیدیم", "تصمیم", "تقسیم",
    "اتفاق", "ایا", "اینکه", "باز", "بعد", "بین", "دست", "سال", "سراغ", "زندگی", "زیاد", "زیادی",
    "ارگانش", "ازمایشات", "استاندارد", "اسلایدها"
}

# Superscript & Subscript character conversion maps
SUPERSCRIPT_CHAR_MAP = {
    '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
    '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
    '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾',
    'n': 'ⁿ'
}
SUBSCRIPT_CHAR_MAP = {
    '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄',
    '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉',
    '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎',
    'a': 'ₐ', 'e': 'ₑ', 'h': 'ₕ', 'i': 'ᵢ', 'j': 'ⱼ', 'k': 'ₖ',
    'l': 'ₗ', 'm': 'ₘ', 'n': 'ₙ', 'o': 'ₒ', 'p': 'ₚ', 'r': 'ᵣ',
    's': 'ₛ', 't': 'ₜ', 'u': 'ᵤ', 'v': 'ᵥ', 'x': 'ₓ'
}

LATEX_MATH_SYMBOL_REPLACEMENTS = [
    # Inequalities and approximations (with optional space after backslash and lookahead safety)
    (r'\\\s*(?:geq|ge)(?![a-zA-Z])', '≥'),
    (r'\\\s*(?:leq|le)(?![a-zA-Z])', '≤'),
    (r'\\\s*pm(?![a-zA-Z])', '±'),
    (r'\\\s*mp(?![a-zA-Z])', '∓'),
    (r'\\\s*times(?![a-zA-Z])', '×'),
    (r'\\\s*cdot(?![a-zA-Z])', '·'),
    (r'\\\s*(?:div|divided)(?![a-zA-Z])', '÷'),
    (r'\\\s*approx(?![a-zA-Z])', '≈'),
    (r'\\\s*(?:neq|ne)(?![a-zA-Z])', '≠'),
    (r'\\\s*sim(?![a-zA-Z])', '~'),
    (r'\\\s*ll(?![a-zA-Z])', '≪'),
    (r'\\\s*gg(?![a-zA-Z])', '≫'),
    (r'\\\s*equiv(?![a-zA-Z])', '≡'),
    # Arrows
    (r'\\\s*(?:to|rightarrow|longrightarrow)(?![a-zA-Z])', '→'),
    (r'\\\s*(?:leftarrow|longleftarrow)(?![a-zA-Z])', '←'),
    (r'\\\s*leftrightarrow(?![a-zA-Z])', '↔'),
    (r'\\\s*Rightarrow(?![a-zA-Z])', '⇒'),
    (r'\\\s*Leftarrow(?![a-zA-Z])', '⇐'),
    (r'\\\s*Leftrightarrow(?![a-zA-Z])', '⇔'),
    (r'\\\s*uparrow(?![a-zA-Z])', '↑'),
    (r'\\\s*downarrow(?![a-zA-Z])', '↓'),
    # Scientific constants / units
    (r'\\\s*infty(?![a-zA-Z])', '∞'),
    (r'\\\s*(?:micro|mu)(?![a-zA-Z])|\\\s*(?:micro|mu)(?=[gmL]|mol)', 'µ'),
    # Greek letters
    (r'\\\s*alpha(?![a-zA-Z])', 'α'),
    (r'\\\s*beta(?![a-zA-Z])', 'β'),
    (r'\\\s*gamma(?![a-zA-Z])', 'γ'),
    (r'\\\s*Delta(?![a-zA-Z])', 'Δ'),
    (r'\\\s*delta(?![a-zA-Z])', 'δ'),
    (r'\\\s*epsilon(?![a-zA-Z])', 'ε'),
    (r'\\\s*theta(?![a-zA-Z])', 'θ'),
    (r'\\\s*lambda(?![a-zA-Z])', 'λ'),
    (r'\\\s*sigma(?![a-zA-Z])', 'σ'),
    (r'\\\s*omega(?![a-zA-Z])', 'ω'),
    (r'\\\s*Omega(?![a-zA-Z])', 'Ω'),
    (r'\\\s*pi(?![a-zA-Z])', 'π'),
    (r'\\\s*kappa(?![a-zA-Z])', 'κ'),
    (r'\\\s*chi(?![a-zA-Z])', 'χ'),
    (r'\\\s*tau(?![a-zA-Z])', 'τ'),
    (r'\\\s*rho(?![a-zA-Z])', 'ρ'),
    (r'\\\s*eta(?![a-zA-Z])', 'η'),
    (r'\\\s*phi(?![a-zA-Z])', 'φ'),
    (r'\\\s*psi(?![a-zA-Z])', 'ψ'),
    (r'\\\s*zeta(?![a-zA-Z])', 'ζ'),
    (r'\\\s*nu(?![a-zA-Z])', 'ν'),
]

def sanitize_latex_math(text: str) -> str:
    """
    Sanitizes LaTeX math notations, inequalities, and delimiters into publication-ready Unicode:
    - Normalizes inline/display math delimiters: '$ ... $', '$$ ... $$', '\\( ... \\)', '\\[ ... \\]'
    - Converts LaTeX inequalities and symbols: '\\ge'/'\\geq' -> '≥', '\\le'/'\\leq' -> '≤',
      including variations with stray spaces like '$\\ ge   1.0 $'
    - Converts operators: '\\pm' -> '±', '\\times' -> '×', '\\approx' -> '≈', '\\neq' -> '≠', '\\div' -> '÷'
    - Converts Greek letters: '\\alpha' -> 'α', '\\beta' -> 'β', '\\mu' -> 'µ', etc.
    - Converts scientific degree and superscripts/subscripts: '^\\circ'/'\\degree' -> '°',
      '^2' -> '²', '^3' -> '³', 'Ca^{2+}' -> 'Ca²⁺', 'HCO_{3}^-' -> 'HCO₃⁻'
    - Extracts text wrappers: '\\text{...}', '\\mathrm{...}', '\\mathbf{...}'
    - Converts simple fractions: '\\frac{a}{b}' -> '(a / b)'
    - Cleans LaTeX escaped symbols (\\%, \\$, \\_, \\&) and unclosed dollar signs.
    """
    if not text or not isinstance(text, str):
        return ""
    t = str(text)

    # 1. Math symbols with optional spaces after backslash (e.g. \ge, \ ge, \  geq)
    for pat, rep in LATEX_MATH_SYMBOL_REPLACEMENTS:
        t = re.sub(pat, rep, t)

    # 2. LaTeX wrappers like \text{...}, \mathrm{...}, \mathbf{...}, \mathit{...}
    t = re.sub(r'\\\s*(?:text|mathrm|mathbf|mathit)\s*\{([^}]*)\}', r'\1', t)

    # 3. Fractions \frac{a}{b} -> (a / b)
    t = re.sub(r'\\\s*frac\s*\{([^}]*)\}\s*\{([^}]*)\}', r'(\1 / \2)', t)

    # 4. Superscripts, subscripts, degree
    t = re.sub(r'(?<=[A-Za-z0-9\)\}\]])\s*\^\s*\{\s*\\circ\s*\}|\^\{\s*\\circ\s*\}|\^\\circ|\\\s*degree(?![a-zA-Z])', '°', t)
    t = re.sub(r'(?<=[A-Za-z0-9\)\}\]])\s*\^\s*\{([0-9\+\-n\(\)a-zA-Z]+)\}|\^\s*\{([0-9\+\-n\(\)a-zA-Z]+)\}',
               lambda m: ''.join(SUPERSCRIPT_CHAR_MAP.get(c, c) for c in (m.group(1) or m.group(2))), t)
    t = re.sub(r'(?<=[A-Za-z0-9\)\}\]])\s*\_\s*\{([0-9\+\-n\(\)a-zA-Z]+)\}|\_\s*\{([0-9\+\-n\(\)a-zA-Z]+)\}',
               lambda m: ''.join(SUBSCRIPT_CHAR_MAP.get(c, c) for c in (m.group(1) or m.group(2))), t)
    t = re.sub(r'(?<=[A-Za-z0-9\)\}\]])\s*\^\s*([0-9\+\-n])|\^\s*([0-9\+\-n])',
               lambda m: SUPERSCRIPT_CHAR_MAP.get(m.group(1) or m.group(2), (m.group(1) or m.group(2))), t)
    t = re.sub(r'(?<=[A-Z\)\}\]])\s*(?<!\\)\_\s*(\d)(?!\d)|(?<=[A-Z][a-z])\s*(?<!\\)\_\s*(\d)(?!\d)',
               lambda m: SUBSCRIPT_CHAR_MAP.get(m.group(1) or m.group(2), (m.group(1) or m.group(2))), t)

    # 5. Spacing around relational/operator symbols when glued directly to digits
    t = re.sub(r'(?<=[≥≤≈≠±])(?=\d)', ' ', t)

    # 6. Delimiters \( ... \), \[ ... \], $$ ... $$, $ ... $ (preserve currency like $500)
    t = re.sub(r'\\\[(.*?)\\\]', r'\1', t)
    t = re.sub(r'\\\((.*?)\\\)', r'\1', t)
    t = re.sub(r'\$\$(.*?)\$\$', r'\1', t)
    t = re.sub(r'\$([^$]*?(?:[A-Za-z_\\^≥≤±×÷=]|,[ \t]*\d)[^$]*?)\$', r'\1', t)

    # 7. Escaped LaTeX characters and stray delimiters
    t = t.replace(r'\%', '%')
    t = t.replace(r'\&', '&')
    t = t.replace(r'\_', '_')
    t = t.replace(r'\[', '').replace(r'\]', '')
    t = t.replace(r'\(', '').replace(r'\)', '')
    t = re.sub(r'\$(?!\d+(?:[,\.]\d+)?(?:\s*(?:million|billion|USD|دلار))?(?:\s|$|[،.,;]))', '', t)

    # 8. Collapse redundant spaces
    t = re.sub(r'[ \t]+', ' ', t)
    return t.strip()

def normalize_for_display(text: str) -> str:
    """
    Normalizes Persian text for publication display:
    - Normalizes basic character encodings (ك -> ک, ي -> ی, ة -> ه)
    - Converts LaTeX math notation ($...$, \\ge, \\pm, etc.) to clean Unicode
    - STRICTLY PRESERVES correct orthography (does NOT alter 'آ' or 'ئ')
    - STRICTLY PRESERVES scientific notation, arrows (→, ⇌, <->), chemical formulas,
      Greek letters (α, β, γ), sub/superscripts (Ca²⁺, HCO₃⁻), inequalities, and punctuation.
    """
    if not text:
        return ""
    text = sanitize_latex_math(text)
    for src, dst in DISPLAY_CHAR_REPLACEMENTS.items():
        text = text.replace(src, dst)
    # Strip diacritics / tashkeel / harakat
    text = re.sub(r'[\u064B-\u065F\u0670]', '', text)
    # Collapse redundant consecutive whitespaces
    text = re.sub(r'[ \t]+', ' ', text)
    return text.strip()

def sanitize_presentation_text(text: str) -> str:
    """
    Sanitizes presentation text from PPTX/PDF extraction:
    - Normalizes LaTeX math notation and delimiters (e.g. $\\ ge 1.0 $ -> ≥ 1.0)
    - Normalizes replacement character \ufffd in numeric ranges (e.g. 2\ufffd5% -> 2-5%)
    - Unifies Unicode dashes (en-dash, em-dash, non-breaking hyphen, minus sign) to standard '-'
    - Unifies curly/smart quotes to standard quotes
    - Strips non-breaking spaces (\u00a0) and stray replacement characters
    """
    if not text:
        return ""
    # 0. Sanitize LaTeX math artifacts
    t = sanitize_latex_math(str(text))
    
    # 1. Normalize non-breaking space
    t = t.replace('\u00a0', ' ')
    
    # 2. Convert Unicode dashes to standard hyphen
    # \u2010 (hyphen), \u2011 (non-breaking hyphen), \u2012 (figure dash),
    # \u2013 (en dash), \u2014 (em dash), \u2015 (horizontal bar), \u2212 (minus sign)
    t = re.sub(r'[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]', '-', t)
    
    # 3. Contextual replacement of \ufffd between digits or digit and %
    t = re.sub(r'(?<=\d)\s*[\ufffd]\s*(?=\d)', '-', t)
    t = re.sub(r'(?<=\d)\s*[\ufffd]\s*(?=%)', '-', t)
    
    # 4. Curly/smart quotes
    t = re.sub(r'[\u2018\u2019\u201b\u2032]', "'", t)
    t = re.sub(r'[\u201c\u201d\u201f\u2033«»]', '"', t)
    
    # 5. Replacement character acting as quote around words (e.g. \ufffdincidentalomas\ufffd)
    t = re.sub(r'[\ufffd](?=[A-Za-z\u0600-\u06FF])', '"', t)
    t = re.sub(r'(?<=[A-Za-z\u0600-\u06FF,])[\ufffd]', '"', t)
    
    # 6. Any remaining \ufffd stripped
    t = t.replace('\ufffd', '')
    
    # Collapse multiple spaces
    t = re.sub(r'[ \t]+', ' ', t)
    return t.strip()

def normalize_for_matching(text: str) -> str:
    """
    Normalizes text for alignment matching and lexical recall:
    - Lowercases English tokens
    - Unifies Arabic/Persian letter variants (آ -> ا, ئ -> ی, etc.)
    - Normalizes digits via COMBINED_DIGITS
    - Strips tashkeel
    - Isolates punctuation while PRESERVING intra-word hyphens in medical compounds (IGFBP-3, TNF-α)
      and scientific notations (Ca²⁺, HCO₃⁻).
    """
    if not text:
        return ""
    text = sanitize_presentation_text(text)
    for src, dst in MATCHING_CHAR_REPLACEMENTS.items():
        text = text.replace(src, dst)
    text = text.translate(COMBINED_DIGITS)
    text = re.sub(r'[\u064B-\u065F\u0670]', '', text)
    # Isolate standalone punctuation without breaking intra-word hyphens in medical compounds
    # Replace Persian & general punctuation except hyphens/slashes within alphanumeric compounds
    text = re.sub(r'[\u060C\u061B\u061F\u0640,\.;:!?()\[\]{}"\'«»—]', ' ', text)
    # Replace standalone hyphens (surrounded by space) while keeping word-internal hyphens
    text = re.sub(r'(?<=\s)-(?=\s)|^-(?=\s)|(?<=\s)-$', ' ', text)
    return text

def normalize_persian_text(text: str) -> str:
    """Standard normalization function (backward-compatible alias to normalize_for_matching)."""
    return normalize_for_matching(text)

# Comprehensive Bilingual Medical Concept Dictionary (English <-> Persian)
BILINGUAL_MEDICAL_CONCEPTS = {
    # Endocrine & Metabolism
    "hyperthyroidism": {"پرکاری", "تیروئید", "هایپرتیروئیدی", "هیپرتیروئیدی"},
    "hypothyroidism": {"کم‌کاری", "تیروئید", "هایپوتیروئیدی", "هیپوتیروئیدی"},
    "thyroid": {"تیروئید", "تیروئیدی"},
    "parathyroid": {"پاراتیروئید", "پاراتیروئیدی"},
    "gland": {"غده", "غدد"},
    "hormone": {"هورمون", "هورمونها", "هورمونهای", "هورمونی"},
    "hormones": {"هورمون", "هورمونها", "هورمونهای", "هورمونی"},
    "synthesis": {"سنتز", "ساخت", "تولید"},
    "secretion": {"ترشح", "ترشحی", "افراز"},
    "inhibition": {"مهار", "بازداری", "مهارکننده"},
    "stimulation": {"تحریک", "برانگیختگی"},
    "regulation": {"تنظیم", "کنترل"},
    "feedback": {"فیدبک", "پسخورد", "بازخورد"},
    "calcium": {"کلسیم"},
    "calcitriol": {"کلسی‌تریول", "کلسیتریول"},
    "phosphorus": {"فسفر"},
    "phosphate": {"فسفات"},
    "glucose": {"گلوکز", "قند"},
    "diabetes": {"دیابت", "قند"},
    "mellitus": {"ملیتوس", "شیرین"},
    "insulin": {"انسولین"},
    "glucagon": {"گلوکاگون"},
    "cortisol": {"کورتیزول"},
    "adrenal": {"آدرنال", "فوق‌کلیه", "فوق‌کلیوی"},
    "pituitary": {"هیپوفیز", "پیتویتری"},
    "hypothalamus": {"هیپوتالاموس"},
    "ulcer": {"زخم"},
    "wagner": {"واگنر"},
    "walker": {"واکر", "بریس"},
    "pneumatic": {"بادی", "پنوماتیک"},
    "aircast": {"ایرکست", "واکر", "بریس"},
    "microvascular": {"میکروواسکولار", "عروق", "ریز"},
    "macrovascular": {"ماکروواسکولار", "عروق", "بزرگ"},
    "glycemic": {"قند", "گلیسمیک", "گلایسمیک", "گلوکز"},
    "statin": {"استاتین"},
    "hypercalcemia": {"هایپرکلسمی", "هیپرکلسمی"},
    "hypocalcemia": {"هایپوکلسمی", "هیپوکلسمی"},
    "hyperparathyroidism": {"هایپرپاراتیروئیدیسم", "هیپرپاراتیروئیدیسم"},
    "hypoparathyroidism": {"هایپوپاراتیروئیدیسم", "هیپوپاراتیروئیدیسم"},
    "hypocalciuric": {"هایپوکلسیمیک", "هیپوکلسیمیک", "هایپوکلسینوریک", "هیپوکلسینوریک", "هایپوکلسینوری"},
    "parathyroid-related": {"پاراتیروئید", "پاراتیروئیدی"},
    "milk-alkali": {"شیر-قلیا", "شیرقلیا", "قلیا"},
    "malignancy": {"بدخیمی", "بدخیم"},
    "malignancies": {"بدخیمی", "بدخیم", "بدخیمی‌ها"},
    "malignancy-related": {"بدخیمی", "بدخیم"},
    "metastasis": {"متاستاز", "متاستازها", "متاستاتیک"},
    "metastases": {"متاستاز", "متاستازها", "متاستاتیک"},
    "metastatic": {"متاستاز", "متاستازها", "متاستاتیک"},
    "leukemia": {"لوسمی", "لوکمی"},
    "lymphoma": {"لنفوم"},
    "myeloma": {"میلوم", "میلوما"},
    "multiple": {"مولتیپل", "چندگانه", "متعدد"},
    "sarcoidosis": {"سارکوئیدوز", "سارکوئیدوزی"},
    "hematologic": {"خونی", "هماتولوژیک", "هماتولوژی"},
    "solid": {"توپر", "سالید"},
    "breast": {"پستان", "سینه"},
    "lithium": {"لیتیوم"},
    "aluminum": {"آلومینیوم", "الومینیوم"},
    "intoxication": {"مسمومیت"},
    "familial": {"فامیلیال", "خانوادگی"},
    "syndrome": {"سندرم", "نشانگان"},
    "failure": {"نارسایی", "شکست"},
    "d-related": {"ویتامین"},
    "vitamin": {"ویتامین"},
    "etiologies": {"اتیولوژی", "علت", "علل", "سبب‌شناسی"},
    "classification": {"طبقه‌بندی", "دسته‌بندی", "تقسیم‌بندی"},
    "tertiary": {"ثالثیه", "سومین"},

    # Cardiovascular
    "hypertension": {"پرفشاری", "فشارخون", "هایپرتانسیون", "هیپرتانسیون", "فشار"},
    "hypotension": {"کاهش", "افت", "فشارخون", "هیپوتانسیون"},
    "cardiovascular": {"قلبی", "عروقی"},
    "cardiac": {"قلب", "قلبی"},
    "heart": {"قلب", "قلبی"},
    "myocardial": {"میوکارد", "میوکاردیال", "قلبی"},
    "infarction": {"انفارکتوس", "سکته"},
    "ischemia": {"ایسکمی", "کاهش", "خونرسانی"},
    "angina": {"آنژین", "درد"},
    "atherosclerosis": {"آترواسکلروز", "آترواسکلروتیک", "تصلب", "شرایین"},
    "cholesterol": {"کلسترول", "چربی"},
    "dyslipidemia": {"دیس‌لیپیدمی", "دیسلیپیدمی", "چربی"},
    "lipid": {"لیپید", "چربی"},
    "lipids": {"لیپیدها", "چربی‌ها", "چربی"},
    "statin": {"استاتین", "استاتین‌ها"},
    "statins": {"استاتین", "استاتین‌ها"},
    "artery": {"شریان", "سرخرگ"},
    "arteries": {"شریان‌ها", "سرخرگ‌ها"},
    "arterial": {"شریانی"},
    "vein": {"ورید", "سیاهرگ"},
    "veins": {"وریدها", "سیاهرگ‌ها"},
    "venous": {"وریدی"},
    "vascular": {"عروق", "عروقی", "رگ"},
    "vessels": {"عروق", "رگ‌ها"},
    "vessel": {"رگ", "عروق"},
    "blood": {"خون", "خونی"},
    "pressure": {"فشار"},
    "systolic": {"سیستولیک", "سیستول"},
    "diastolic": {"دیاستولیک", "دیاستول"},
    "tachycardia": {"تاکی‌کاردی", "تندتپشی", "تپش"},
    "bradycardia": {"برادی‌کاردی", "کندتپشی"},
    "arrhythmia": {"آریتمی", "بی‌نظمی"},
    "thrombosis": {"ترومبوز", "لخته"},
    "thrombus": {"ترومبوز", "لخته"},
    "embolism": {"آمبولی"},
    "embolus": {"آمبولی"},
    "stroke": {"سکته", "مغزی"},

    # Renal & Urinary
    "renal": {"کلیه", "کلیوی", "رنال"},
    "kidney": {"کلیه", "کلیوی"},
    "kidneys": {"کلیه‌ها", "کلیوی"},
    "nephrotic": {"نفروتیک"},
    "nephritic": {"نفریتیک"},
    "glomerulus": {"گلومرول"},
    "glomerular": {"گلومرولی", "گلومرولار"},
    "tubule": {"توبول", "لوله‌چه"},
    "tubular": {"توبولار", "توبولی"},
    "podocyte": {"پودوسیت"},
    "proteinuria": {"پروتئینوری", "دفع", "پروتئین"},
    "hematuria": {"هماچوری", "خون", "ادرار"},
    "hypoalbuminemia": {"هیپوآلبومینمی", "کاهش", "آلبومین"},
    "hyperlipidemia": {"هیپرلیپیدمی", "چربی", "بالا"},
    "creatinine": {"کراتینین"},
    "filtration": {"فیلتراسیون", "تصفیه"},
    "reabsorption": {"بازتجذب"},
    "excretion": {"دفع"},
    "urine": {"ادرار", "ادراری"},
    "urinary": {"ادرار", "ادراری"},
    "dialysis": {"دیالیز"},

    # Pulmonary
    "pulmonary": {"ریه", "ریوی", "پولمونری"},
    "lung": {"ریه", "ریوی"},
    "lungs": {"ریه‌ها", "ریوی"},
    "respiratory": {"تنفسی", "تنفس"},
    "dyspnea": {"تنگی", "نفس", "دیسپنه"},
    "cough": {"سرفه"},
    "hypoxia": {"هیپوکسی", "کاهش", "اکسیژن"},
    "pneumonia": {"پنومونی", "ذات‌الریه", "عفونت"},
    "asthma": {"آسم"},
    "bronchial": {"برونش", "نایژه‌ای"},

    # Gastrointestinal & Hepatic
    "hepatic": {"کبد", "کبدی", "هپاتیک"},
    "liver": {"کبد", "کبدی"},
    "adult": {"بالغ", "بزرگسال", "بزرگسالان"},
    "normal": {"طبیعی", "نرمال"},
    "weight": {"وزن"},
    "weighs": {"وزن", "دارد"},
    "weigh": {"وزن"},
    "gm": {"گرم", "g", "gm"},
    "g": {"گرم", "g"},
    "gram": {"گرم"},
    "grams": {"گرم"},
    "adjacent": {"مجاور", "همجوار", "نزدیک"},
    "lost": {"از دست رفته", "تخریب", "نابودی"},
    "divides": {"تقسیم", "انشعاب"},
    "centered": {"مرکزی", "مرکز"},
    "periphery": {"محیطی", "پیرامون", "حاشیه"},
    "closest": {"نزدیک‌ترین", "نزدیکتر", "مجاور"},
    "farthest": {"دورترین", "دورتر"},
    "portal": {"پورت", "پورتال", "ورید پورت"},
    "vein": {"ورید", "سیاهرگ"},
    "veins": {"وریدها", "سیاهرگ‌ها"},
    "artery": {"شریان", "سرخرگ"},
    "arteries": {"شریان‌ها", "سرخرگ‌ها"},
    "duct": {"مجرا", "کانال"},
    "ducts": {"مجاری", "مجرها"},
    "lobule": {"لوبول", "لوبولار"},
    "lobules": {"لوبول‌ها"},
    "acinus": {"آسینوس", "آسینار"},
    "acini": {"آسینوس‌ها", "آسینی"},
    "hepatocyte": {"هپاتوسیت", "سلول کبدی", "هپاتوسیت‌ها"},
    "hepatocytes": {"هپاتوسیت‌ها", "هپاتوسیت", "سلول‌های کبدی"},
    "sinusoid": {"سینوزوئید", "سینوزوئیدها", "سینوسوئید"},
    "sinusoids": {"سینوزوئیدها", "سینوسوئید"},
    "regeneration": {"بازسازی", "ترمیم", "تکثیر"},
    "necrosis": {"نکروز", "بافت‌مردگی"},
    "apoptosis": {"آپوپتوز", "مرگ برنامه‌ریزی‌شده"},
    "inflammation": {"التهاب"},
    "fibrosis": {"فیبروز"},
    "steatosis": {"استئاتوز", "کبد چرب"},
    "cholestasis": {"کلستاز", "ایست صفرا"},
    "proliferation": {"تکثیر", "رشد"},
    "cirrhosis": {"سیروز"},
    "hepatitis": {"هپاتیت", "التهاب", "کبد"},
    "jaundice": {"یرقان", "زردی"},
    "biliary": {"صفراوی", "صفرا"},
    "bile": {"صفرا"},
    "gastric": {"معده", "معدی"},
    "stomach": {"معده", "معدی"},
    "ulcer": {"زخم"},
    "ulcers": {"زخم‌ها", "زخم"},
    "peptic": {"پپتیک", "گوارشی"},
    "duodenum": {"دوازدهه", "اثنی‌عشر", "اثنی عشر"},
    "duodenal": {"دوازدهه", "اثنی‌عشر", "اثنی عشر"},
    "mucosal": {"مخاطی", "مخاط"},
    "mucosa": {"مخاط", "مخاطی"},
    "defect": {"نقص", "ضایعه", "آسیب"},
    "defects": {"نقایص", "ضایعات", "آسیب‌ها"},
    "smoking": {"سیگار", "دخانیات", "استعمال دخانیات"},
    "smoker": {"سیگاری", "مصرف‌کننده دخانیات"},
    "smokers": {"سیگاری‌ها", "افراد سیگاری"},
    "dyspepsia": {"سوء هاضمه", "سوءهاضمه", "دیس‌پپسی", "دیس پپسی"},
    "bleeding": {"خونریزی", "خون‌ریزی"},
    "hemorrhage": {"خونریزی", "خون‌ریزی"},
    "perforation": {"سوراخ‌شدگی", "سوراخ شدگی", "پرفوراسیون", "پارگی"},
    "obstruction": {"انسداد", "گرفتگی"},
    "epigastric": {"اپی‌گاستر", "اپی گاستر", "رو دل", "بالای شکم"},
    "eradication": {"ریشه‌کنی", "ریشه کنی", "پاکسازی"},
    "recurrence": {"عود", "بازگشت"},
    "healing": {"ترمیم", "بهبودی", "التیام"},
    "endoscopy": {"آندوسکوپی", "اندوسکوپی"},
    "biopsy": {"بیوپسی", "نمونه‌برداری", "نمونه برداری"},
    "nausea": {"تهوع"},
    "vomiting": {"استفراغ"},
    "pud": {"pud", "زخم پپتیک", "زخم گوارشی"},
    "gerd": {"gerd", "ریفلاکس", "رفلاکس", "بازگشت اسید"},
    "ppi": {"ppi", "مهارکننده پمپ پروتون"},
    "nsaids": {"nsaids", "nsaid", "ضدالتهاب غیر استروئیدی", "ضدالتهاب غیرکورتونی", "مسکن"},
    "egd": {"egd", "آندوسکوپی", "اندوسکوپی"},
    "ubt": {"ubt", "تست تنفسی اوره"},
    "sat": {"sat", "آنتی ژن مدفوعی"},
    "rut": {"rut", "تست سریع اوره‌آز"},
    "fd": {"fd", "سوءهاضمه عملکردی"},
    "zes": {"zes", "زولینگر الیسون", "زولینگر-الیسون"},
    "maltoma": {"مالتوما", "maltoma"},
    "helicobacter": {"هلیکوباکتر"},
    "pylori": {"پیلوری"},
    "intestinal": {"روده‌ای", "روده"},
    "bowel": {"روده"},
    "colon": {"کولون", "روده"},
    "pancreas": {"پانکراس", "لوزالمعده"},
    "pancreatitis": {"پانکراتیت"},

    # Pathology & Clinical Oncology
    "etiology": {"اتیولوژی", "علت", "سبب‌شناسی"},
    "pathogenesis": {"پاتوژنز", "بیماری‌زایی"},
    "pathophysiology": {"پاتوفیزیولوژی"},
    "pathology": {"پاتولوژی", "آسیب‌شناسی"},
    "diagnosis": {"تشخیص", "تشخیصی"},
    "treatment": {"درمان", "درمانی"},
    "therapy": {"درمان", "درمانی", "تراپی"},
    "management": {"مدیریت", "اداره"},
    "prognosis": {"پیش‌آگهی", "پروگنوز"},
    "prevention": {"پیشگیری"},
    "intro": {"مقدمه"},
    "introduction": {"مقدمه"},
    "complication": {"عوارض", "پیامد"},
    "complications": {"عوارض", "پیامدها"},
    "symptom": {"علامت", "نشانه"},
    "symptoms": {"علائم", "نشانه‌ها"},
    "sign": {"نشانه", "علامت"},
    "signs": {"نشانه‌ها", "علائم"},
    "manifestation": {"تظاهر", "علامت"},
    "manifestations": {"تظاهرات", "علائم", "نشانه‌ها"},
    "acute": {"حاد"},
    "chronic": {"مزمن"},
    "primary": {"اولیه"},
    "secondary": {"ثانویه"},
    "benign": {"خوش‌خیم"},
    "malignant": {"بدخیم"},
    "carcinoma": {"کارسینوما", "سرطان"},
    "adenoma": {"آدنوم", "تومور"},
    "tumor": {"تومور", "توده"},
    "tumors": {"تومورها", "توده‌ها"},
    "cancer": {"سرطان"},
    "mass": {"توده", "ماس"},
    "nodule": {"ندول", "گرهک"},
    "nodules": {"ندول‌ها", "گرهک‌ها"},
    "lesion": {"ضایعه"},
    "lesions": {"ضایعات"},
    "hyperplasia": {"هیپرپلازی", "هایپرپلازی"},
    "hypertrophy": {"هیپرتروفی"},
    "atrophy": {"آتروفی", "تحلیل"},
    "necrosis": {"نکروز", "بافت‌مردگی"},
    "apoptosis": {"آپوپتوز", "مرگ"},
    "inflammation": {"التهاب", "التهابی"},
    "inflammatory": {"التهابی"},
    "infection": {"عفونت", "عفونی"},
    "infectious": {"عفونی"},
    "fever": {"تب"},
    "pain": {"درد"},
    "edema": {"ادم", "ورم"},
    "fatigue": {"خستگی"},
    "weakness": {"ضعف"},
    "loss": {"کاهش", "ازدست‌دادن"},
    "gain": {"افزایش", "اضافه"},
    "weight": {"وزن"},

    # Pharmacology & Clinical Methodology
    "monotherapy": {"تک‌دارویی", "مونوتراپی"},
    "combination": {"ترکیبی", "ترکیب"},
    "dosage": {"دوز", "مقدار", "دوزاژ"},
    "dose": {"دوز", "مقدار"},
    "daily": {"روزانه", "روزی"},
    "target": {"هدف", "تارگت"},
    "reduction": {"کاهش", "افت"},
    "increase": {"افزایش", "بالا"},
    "increased": {"افزایش", "بالا", "افزایش‌یافته"},
    "decrease": {"کاهش", "پایین"},
    "decreased": {"کاهش", "پایین", "کاهش‌یافته"},
    "associated": {"همراه", "مرتبط"},
    "receptor": {"گیرنده", "رسپتور"},
    "receptors": {"گیرنده‌ها", "رسپتورها"},
    "inhibitor": {"مهارکننده"},
    "inhibitors": {"مهارکننده‌ها"},
    "agonist": {"آگونیست"},
    "agonists": {"آگونیست‌ها"},
    "antagonist": {"آنتاگونیست"},
    "antagonists": {"آنتاگونیست‌ها"},
    "first-line": {"خط", "اول", "اولیه"},
    "second-line": {"خط", "دوم"},
    "initial": {"اولیه", "شروع"},
    "drug": {"دارو", "دارویی"},
    "drugs": {"داروها", "دارویی"},
    "medication": {"دارو", "داروها"},
    "medications": {"داروها", "دارو"},
    "adults": {"بالغین", "بزرگسالان", "افراد"},
    "older": {"مسن‌تر", "بالاتر", "بزرگتر"},
    "years": {"سال", "ساله"},
    "lifestyle": {"سبک", "زندگی"},
    "guideline": {"راهنما", "گایدلاین"},
    "guidelines": {"راهنماها", "گایدلاین"},
    "criteria": {"معیار", "معیارها", "کرایتیریا"},
    "screening": {"غربالگری"},
    "biopsy": {"بیوپسی", "نمونه‌برداری"},
    "surgery": {"جراحی"},
    "surgical": {"جراحی"},
    "resection": {"رزکسیون", "برداشتن"},
    "patient": {"بیمار"},
    "patients": {"بیماران", "بیمار"},
    "risk": {"خطر", "ریسک"},
    "factor": {"عامل", "فاکتور"},
    "factors": {"عوامل", "فاکتورها"},
    "mechanism": {"مکانیسم", "سازوکار"},
    "pathway": {"مسیر", "پات‌وی"},
    "resistance": {"مقاومت"},
    "sensitivity": {"حساسیت"},
    "level": {"سطح", "میزان"},
    "levels": {"سطوح", "میزان‌ها", "مقادیر"},
    "high": {"بالا", "شدید", "پرتوان"},
    "intensity": {"شدت", "پرتوان", "توان"},
    "low": {"پایین", "کم"},
    "moderate": {"متوسط"},
    "severe": {"شدید"},
    "mild": {"خفیف"},
    "goiter": {"گواتر"},
    "tremor": {"لرزش", "ترمور"},
    "tremors": {"لرزش", "ترمور"},
    "follicular": {"فولیکولار", "فولیکولی"},
    "follicle": {"فولیکول"},
    "cell": {"سلول", "سلولها", "سلولی"},
    "cells": {"سلول", "سلولها", "سلولی", "سلولهای"},
    "antibody": {"آنتی بادی", "پادتن"},
    "antibodies": {"آنتی بادی", "پادتن", "پادتنها"},
    "clinical": {"بالینی"},
    "manifestation": {"تظاهر", "تظاهرات", "علامت"},
    "manifestations": {"تظاهر", "تظاهرات", "علامت"},
    "dysfunction": {"اختلال", "نارسایی", "دیسفانکشن"},
    "excess": {"افزایش", "مازاد", "بیش از حد"},
    "increase": {"افزایش", "بالا رفتن"},
    "increased": {"افزایش یافته", "افزایش"},
    "decrease": {"کاهش", "پایین امدن"},
    "decreased": {"کاهش یافته", "کاهش"}
}

# Persian Clinical Pharmacology & Intervention Keywords
PERSIAN_PHARMA_INTERVENTIONS = {
    "متیمازول": "methimazole",
    "پروپیل‌تیواوراسیل": "propylthiouracil",
    "لووتیروکسین": "levothyroxine",
    "پروپرانولول": "propranolol",
    "آتنولول": "atenolol",
    "متوپرولول": "metoprolol",
    "متفورمین": "metformin",
    "گلی‌بن‌کلامید": "glibenclamide",
    "آسپرین": "aspirin",
    "کلوپیدوگرل": "clopidogrel",
    "هپارین": "heparin",
    "وارفارین": "warfarin",
    "ریواروکسابان": "rivaroxaban",
    "آپیکسابان": "apixaban",
    "کاپتوپریل": "captopril",
    "انالاپریل": "enalapril",
    "لوزارتان": "losartan",
    "والسارتان": "valsartan",
    "آملودیپین": "amlodipine",
    "دیلتیازم": "diltiazem",
    "وراپامیل": "verapamil",
    "هیدروکلروتیازید": "hydrochlorothiazide",
    "فوروزماید": "furosemide",
    "اسپیرونولاکتون": "spironolactone",
    "آتورواستاتین": "atorvastatin",
    "روزوواستاتین": "rosuvastatin",
    "سیمواستاتین": "simvastatin",
    "دگزامتازون": "dexamethasone",
    "پردنیزولون": "prednisolone",
    "هیدروکورتیزون": "hydrocortisone",
    "امپرازول": "omeprazole",
    "پانتوپرازول": "pantoprazole",
    "لانسوپرازول": "lansoprazole",
    "اسموپرازول": "esomeprazole",
    "رابپرازول": "rabeprazole",
    "کلاریترومایسین": "clarithromycin",
    "آموکسی‌سیلین": "amoxicillin",
    "مترونیدازول": "metronidazole",
    "بیسموت": "bismuth",
    "تتراسایکلین": "tetracycline",
    "فاموتیدین": "famotidine",
    "رانیتیدین": "ranitidine",
    "سوکرالفیت": "sucralfate",
    "سفتریاکسون": "ceftriaxone",
    "وانکومایسین": "vancomycin",
    "مروپنم": "meropenem",
    "آزیترومایسین": "azithromycin",
    "سیپروفلوکساسین": "ciprofloxacin",
    "تیروئیدکتومی": "thyroidectomy",
    "پاراتیروئیدکتومی": "parathyroidectomy",
}


def parse_time_to_seconds(time_str: str) -> Optional[int]:
    """
    Parses MM:SS or HH:MM:SS into seconds, normalizing both Arabic and Persian digits.
    Enforces valid clock ranges:
    - 2 parts (MM:SS): seconds must be in range 0..59
    - 3 parts (HH:MM:SS): minutes and seconds must be in range 0..59
    Returns None if timestamp contains invalid range values (e.g. 12:99, 99:99).
    """
    if not time_str:
        return None
    time_str = str(time_str).strip()
    time_str = time_str.translate(COMBINED_DIGITS)
    
    m = re.search(r'(\d+):(\d+)(?::(\d+))?', time_str)
    if not m:
        return None
    parts = [int(p) for p in m.groups() if p is not None]
    if len(parts) == 2:
        minutes, seconds = parts[0], parts[1]
        if seconds >= 60:
            return None
        return minutes * 60 + seconds
    elif len(parts) == 3:
        hours, minutes, seconds = parts[0], parts[1], parts[2]
        if hours >= 24 or minutes >= 60 or seconds >= 60:
            return None
        return hours * 3600 + minutes * 60 + seconds
    return None


def format_seconds_to_time(seconds: int) -> str:
    """Formats seconds into MM:SS or HH:MM:SS."""
    if seconds is None:
        return "00:00"
    seconds = max(0, int(seconds))
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"

def extract_start_timestamp(time_input: Any) -> Optional[str]:
    """
    Extracts the start timestamp (MM:SS or HH:MM:SS) from various formats:
    - "04:30 - 07:45" -> "04:30"
    - "04:30 الی 07:45" -> "04:30"
    - "دقیقه 04:30" -> "04:30"
    - "۰۴:۳۰ - ۰۷:۴۵" -> "04:30"
    - ["04:30", "07:45"] -> "04:30"
    - "04:30" -> "04:30"
    - 270 (int/float seconds) -> "04:30"
    """
    if time_input is None:
        return None
    if isinstance(time_input, (int, float)):
        return format_seconds_to_time(int(time_input))
    if isinstance(time_input, (list, tuple)) and time_input:
        time_input = time_input[0]
    
    s = str(time_input).strip().translate(COMBINED_DIGITS)
    for sep in ['-', '–', '—', 'to', 'الی', 'تا']:
        if sep in s:
            s = s.split(sep)[0].strip()
            break
            
    m = re.search(r'\b(?:\d{1,2}:)?\d{1,2}:\d{2}\b', s)
    if m:
        return m.group(0)
    m2 = re.search(r'(?:\d{1,2}:)?\d{1,2}:\d{2}', s)
    if m2:
        return m2.group(0)
    return s if s else None

def flatten_spoken_lecture(val: Union[str, List[object], None]) -> str:
    """Safely flattens spoken_lecture whether it is stored as a str, list[str], or None."""
    if not val:
        return ""
    if isinstance(val, str):
        return val
    if isinstance(val, (list, tuple)):
        return " ".join(str(x).strip() for x in val if x)
    return str(val)

def extract_timestamps(text: str) -> List[int]:
    """Extracts all timestamps (MM:SS or HH:MM:SS) from text in seconds, normalizing Persian/Arabic digits."""
    if not text:
        return []
    norm = text.translate(COMBINED_DIGITS)
    raw_matches = re.findall(r'(\d{1,2}:\d{2}(?::\d{2})?)', norm)
    secs = []
    for m in raw_matches:
        s = parse_time_to_seconds(m)
        if s is not None:
            secs.append(s)
    return secs

def extract_tokens(text_or_lines: Union[str, List[str]], max_stem_len: Optional[int] = None) -> Set[str]:
    """
    Extracts medical tokens, clinical terms, dosages, formulas, and acronyms.
    Features specialized preservation for:
    - Hyphenated/slashed compounds: IGFBP-3, TNF-α, IL-6, T3/T4, Na+/K+, Gs-α
    - Chemical formulas and ion notations: Ca²⁺, Na⁺, HCO₃⁻, H₂CO₃, CO2
    - Clinical measurements, percentages, dosages: 7%, 10%, 25mg, 120mmHg
    - Persian clinical words >= 3 chars

    Stem length parameter `max_stem_len`:
    Default is None (unabridged full tokens). In medical terminology processing, unabridged
    tokens are strictly necessary to prevent catastrophic prefix collisions (e.g. 'hypo-' vs 'hyper-',
    'hypocalcemia' vs 'hypercalcemia', 'hypoglycemia' vs 'hyperglycemia'). Callers may explicitly
    provide max_stem_len only when intentionally bounding token length for fuzzy index hashing.
    """
    if isinstance(text_or_lines, str):
        lines = [text_or_lines]
    elif isinstance(text_or_lines, (list, tuple, set)):
        lines = list(text_or_lines)
    else:
        lines = [str(text_or_lines)]

    tokens = set()
    for line in lines:
        if not line:
            continue
        line_norm = normalize_for_matching(str(line))
        
        # 1. Specialized Medical Compounds (hyphenated, slashed, or dotted acronyms/chemicals)
        # Matches: IGFBP-3, TNF-α, IL-6, T3/T4, Gs-α, etc.
        compounds = re.findall(r'(?:(?<=[\s\(\[\{,\.;:!?])|^)[A-Za-z0-9α-ωΑ-Ω²³⁺⁻₀-₉]+(?:[-/][A-Za-z0-9α-ωΑ-Ω²³⁺⁻₀-₉]+)+(?=(?:[\s\(\[\{,\.;:!?\)\]\}]|$))', line_norm)
        for comp in compounds:
            cl = comp.lower()
            if cl not in STOPWORDS:
                tokens.add(cl)
                
        # 2. Medical acronyms, receptor notations, and chemical ion formulas
        # Matches: Ca²⁺, Na⁺, HCO₃⁻, T3, T4, PTH, GH, CrCl, D2, β1, etc.
        chem_ions = re.findall(r'(?:(?<=[\s\(\[\{,\.;:!?])|^)[A-Za-zα-ωΑ-Ω][A-Za-z0-9α-ωΑ-Ω²³⁺⁻₀-₉]{1,}(?=(?:[\s\(\[\{,\.;:!?\)\]\}]|$))', line_norm)
        for ci in chem_ions:
            cil = ci.lower()
            if cil not in STOPWORDS and not cil.isdigit():
                tok = cil[:max_stem_len] if max_stem_len else cil
                tokens.add(tok)

        # 3. Clinical measurements, percentages, and dosages
        # Matches: 7%, 10%, 25mg, 120mmHg, 5ug, etc.
        dosages = re.findall(r'(?:(?<=[\s\(\[\{,\.;:!?])|^)\d+(?:\.\d+)?(?:%|mg|mcg|μg|g|kg|ml|l|mmhg|mmol|meq|iu|u|bpm)(?=(?:[\s\(\[\{,\.;:!?\)\]\}]|$))', line_norm)
        for ds in dosages:
            tokens.add(ds.lower())

        # 4. Persian clinical and general words of length >= 3
        fa_words = re.findall(r'[\u0600-\u06FF]{3,}', line_norm)
        for w in fa_words:
            if w not in STOPWORDS:
                tokens.add(w)
                
    return tokens

# Populate normalized forms of Persian pharma interventions
_norm_pharma = {}
for fa_drug, en_drug in PERSIAN_PHARMA_INTERVENTIONS.items():
    _norm_pharma[fa_drug] = en_drug
    for t in extract_tokens([fa_drug]):
        _norm_pharma[t] = en_drug
PERSIAN_PHARMA_INTERVENTIONS.update(_norm_pharma)

# Generic Persian words that CANNOT by themselves count as sufficient evidence for medical concepts
GENERIC_PERSIAN_WORDS = {
    "کاهش", "افزایش", "فشار", "تیروئید",
    "بالا", "پایین", "زیاد", "کم", "درد", "بیماری", "بیمار",
    "سطح", "سطوح", "میزان", "علامت", "عامل", "خطر", "شدید", "خفیف", "متوسط"
}

# Pre-normalized tokens for generic Persian words to guarantee bulletproof filtering across orthographic variants
NORMALIZED_GENERIC_PERSIAN_WORDS = {
    t for w in GENERIC_PERSIAN_WORDS for t in extract_tokens([w])
}

# Multi-word Concept Phrases for concepts requiring multi-word grounding
BILINGUAL_CONCEPT_PHRASES = {
    # Weight
    ("weight", "loss"): ["کاهش وزن", "افت وزن", "لاغری"],
    ("weight", "gain"): ["افزایش وزن", "چاقی"],
    # Anatomy, Liver & Pathology
    ("portal", "vein"): ["ورید پورت", "سیاهرگ باب", "ورید باب"],
    ("hepatic", "artery"): ["شریان کبدی", "سرخرگ کبدی"],
    ("bile", "duct"): ["مجرای صفراوی", "مجرای صفرا", "مجاری صفراوی"],
    ("portal", "triad"): ["تریاد پورت", "سه‌گانه پورت"],
    ("space", "of", "disse"): ["فضای دیس"],
    ("canal", "of", "hering"): ["کانال هرینگ", "مجرای هرینگ"],
    ("central", "vein"): ["ورید مرکزی", "سیاهرگ مرکزی"],
    ("kupffer", "cells"): ["سلول‌های کوپفر", "سلول کوپفر"],
    ("kupffer", "cell"): ["سلول کوپفر", "سلول‌های کوپفر"],
    # Peptic & Upper GI
    ("peptic", "ulcer"): ["زخم پپتیک", "زخم گوارشی", "زخم معده و دوازدهه"],
    ("gastric", "ulcer"): ["زخم معده"],
    ("duodenal", "ulcer"): ["زخم دوازدهه", "زخم اثنی عشر", "زخم اثنی‌عشر"],
    ("older", "age"): ["سن بالا", "افزایش سن", "سنین بالا", "سنین بالاتر"],
    ("risk", "factor"): ["عامل خطر", "فاکتور خطر", "عوامل خطر"],
    ("risk", "factors"): ["عوامل خطر", "فاکتورهای خطر"],
    ("mucosal", "defect"): ["نقص مخاطی", "ضایعه مخاطی"],
    ("h.", "pylori"): ["هلیکوباکتر پیلوری", "هلیکوباکتر", "اچ پیلوری"],
    ("helicobacter", "pylori"): ["هلیکوباکتر پیلوری", "هلیکوباکتر"],
    # Thyroid
    ("hyperthyroidism",): ["پرکاری تیروئید", "هیپرتیروئیدی", "تیروتوکسیکوز"],
    ("hypothyroidism",): ["کم کاری تیروئید", "هیپوتیروئیدی"],
    ("thyroid", "hormone"): ["هورمون تیروئید", "هورمون تیروئیدی", "هورمونهای تیروئید"],
    ("thyroid", "gland"): ["غده تیروئید"],
    ("thyroid", "follicular"): ["فولیکول تیروئید", "سلول های تیروئید", "فولیکولار تیروئید"],
    ("follicular", "cells"): ["سلول های فولیکولار", "سلولهای فولیکولار", "سلول های تیروئید", "سلولهای تیروئید"],
    ("thyroid", "nodule"): ["ندول تیروئید", "گره تیروئید"],
    # Cardiovascular
    ("heart", "failure"): ["نارسایی قلبی", "نارسایی قلب", "افت کارکرد قلب"],
    ("cardiovascular", "disease"): ["بیماری قلبی عروقی", "بیماریهای قلبی عروقی", "حوادث قلبی عروقی"],
    ("cardiovascular",): ["قلبی عروقی", "قلبی-عروقی", "کاردیوواسکولار"],
    ("blood", "pressure"): ["فشار خون", "پرفشاری خون"],
    ("hypertension",): ["فشار خون", "پرفشاری خون", "هایپرتانسیون"],
    ("hypotension",): ["افت فشار خون", "کاهش فشار خون", "هیپوتانسیون"],
    ("myocardial", "infarction"): ["سکته قلبی", "انفارکتوس میوکارد", "حمله قلبی"],
    # Liver / Hepatic
    ("liver", "cirrhosis"): ["سیروز کبدی", "سیروز کبد"],
    ("hepatic", "failure"): ["نارسایی کبدی", "نارسایی کبد"],
    ("liver", "failure"): ["نارسایی کبدی", "نارسایی کبد"],
    ("fatty", "liver"): ["کبد چرب", "استئاتوز کبدی"],
    ("portal", "hypertension"): ["فشار ورید باب", "پرفشاری پورت", "فشار پورت"],
    ("hepatic", "encephalopathy"): ["انسفالوپاتی کبدی", "آنسفالوپاتی کبدی"],
    # Metabolic & Endocrine
    ("fasting", "glucose"): ["قند ناشتا", "قند خون ناشتا", "گلوکز ناشتا"],
    ("plasma", "glucose"): ["قند پلاسما", "گلوکز پلاسما"],
    ("fasting", "plasma", "glucose"): ["قند خون ناشتا", "قند ناشتای پلاسما", "گلوکز پلاسما ناشتا", "قند ناشتا"],
    ("hormone", "synthesis"): ["سنتز هورمون", "تولید هورمون", "ساخت هورمون"],
    ("increased", "synthesis"): ["افزایش سنتز", "افزایش تولید", "سنتز بیش از حد"],
    ("decreased", "synthesis"): ["کاهش سنتز", "کاهش تولید"],
    ("adrenal", "hyperplasia"): ["هایپرپلازی آدرنال", "هیپرپلازی ادرنال", "بزرگی آدرنال"],
    ("pituitary", "microadenoma"): ["میکروآدنوم هیپوفیز", "میکروادنوم هیپوفیز", "ادنوم هیپوفیز"],
    ("circadian", "rhythm"): ["ریتم شبانه روزی", "ریتم سیرکادین", "ریتم روزانه"],
    ("cushing", "disease"): ["بیماری کوشینگ", "سندرم کوشینگ"],
    # Clinical Signs & Management
    ("clinical", "manifestations"): ["علائم بالینی", "تظاهرات بالینی", "نشانه های بالینی"],
    ("clinical", "features"): ["ویژگی های بالینی", "یافته های بالینی", "تظاهرات بالینی"],
    ("physical", "examination"): ["معاینه بالینی", "معاینات فیزیکی", "معاینه فیزیکی"],
    ("lifestyle", "management"): ["اصلاح سبک زندگی", "تغییر سبک زندگی", "مدیریت سبک زندگی"],
    ("statin", "therapy"): ["درمان با استاتین", "استاتین تراپی", "مصرف استاتین"],
    ("risk", "factor"): ["عامل خطر", "فاکتور خطر", "عوامل خطر"],
    ("risk", "reduction"): ["کاهش خطر", "کاهش ریسک"],
    ("secondary", "prevention"): ["پیشگیری ثانویه", "پیشگیری درجه دو"],
    ("primary", "prevention"): ["پیشگیری اولیه", "پیشگیری درجه یک"],
    # Renal
    ("renal", "failure"): ["نارسایی کلیه", "نارسایی کلیوی"],
    ("kidney", "failure"): ["نارسایی کلیه", "نارسایی کلیوی"],
    # Diabetic Complications & Orthotics
    ("aircast", "walker"): ["واکر بادی", "واکر ایرکست", "بریس ایرکست", "واکر پنوماتیک"],
    ("pneumatic", "walker"): ["واکر بادی", "واکر پنوماتیک"],
    ("diabetic", "foot"): ["پای دیابتی", "زخم پای دیابتی", "پای دیابتیک"],
    ("conversion", "kit"): ["کیت تبدیل", "کیت مبدل"],
    ("glycemic", "control"): ["کنترل قند", "کنترل گلوکز", "کنترل گلایسمیک"],
    ("organ", "protection"): ["محافظت از اعضا", "حفاظت از ارگان", "حفاظت ارگانها", "حفاظت کلیوی و قلبی"],
    ("paradigm", "shift"): ["تغییر پارادایم", "تغییر رویکرد", "چرخش رویکرد", "تحول بنیادین"],
    ("microvascular", "complications"): ["عوارض میکروواسکولار", "عوارض عروق ریز"],
    ("macrovascular", "complications"): ["عوارض ماکروواسکولار", "عوارض عروق بزرگ"],
    ("wagner", "classification"): ["طبقه بندی واگنر", "درجه بندی واگنر", "سیستم واگنر"],
    ("ulcer", "classification"): ["طبقه بندی زخم", "درجه بندی زخم"],
    ("statin", "intensity"): ["شدت استاتین", "دوز استاتین"],
    ("comprehensive", "care"): ["مراقبت جامع", "مراقبت های جامع", "پایش جامع"],
}

# Specific, unambiguous Persian medical synonyms (strictly non-generic)
SPECIFIC_MEDICAL_TERMS = {
    "tachycardia": {"تاکی کاردی", "تندتپشی"},
    "bradycardia": {"برادی کاردی", "کندتپشی"},
    "hyperthyroidism": {"تیروتوکسیکوز", "هیپرتیروئیدی"},
    "hypothyroidism": {"هیپوتیروئیدی"},
    "goiter": {"گواتر"},
    "tremor": {"ترمور", "لرزش"},
    "tremors": {"ترمور", "لرزش"},
    "synthesis": {"سنتز"},
    "follicular": {"فولیکولار", "فولیکولی"},
    "pathogenesis": {"پاتوژنز"},
    "pathophysiology": {"پاتوفیزیولوژی"},
    "cirrhosis": {"سیروز"},
    "fibrosis": {"فیبروز"},
    "ascites": {"اسیت", "آسیت"},
    "varices": {"واریس"},
    "encephalopathy": {"انسفالوپاتی", "آنسفالوپاتی"},
    "hyperammonemia": {"هیپرامونمی", "هایپرآمونمی"},
    "calcification": {"کلسیفیکاسیون"},
    "psammoma": {"ساموما", "پساموما"},
    "hyperplasia": {"هایپرپلازی", "هیپرپلازی"},
    "microadenoma": {"میکروادنوم", "میکروآدنوم"},
    "adenoma": {"ادنوم", "آدنوم"},
    "cortisol": {"کورتیزول"},
    "atorvastatin": {"اتورواستاتین", "آتورواستاتین"},
    "statin": {"استاتین"},
    "cholesterol": {"کلسترول"},
    "atherosclerotic": {"اترواسکلروتیک", "آترواسکلروتیک"},
    "biopsy": {"بیوپسی"},
    "resection": {"رزکسیون"},
    "carcinoma": {"کارسینوم"},
    "neoplasm": {"نئوپلاسم"},
    "metastasis": {"متاستاز"},
    "microscopic": {"میکروسکوپی"},
    "parathyroid": {"پاراتیروئید"},
    "insulin": {"انسولین"},
    "thyroxine": {"تیروکسین"},
    "antibody": {"پادتن", "انتی بادی", "آنتی بادی"},
    "antibodies": {"پادتنها", "پادتن", "انتی بادی", "آنتی بادی"},
    "thyroiditis": {"تیروئیدیت"},
    "thrombosis": {"ترومبوز"},
    "ischemia": {"ایسکمی"},
    "infarction": {"انفارکتوس"},
    "arrhythmia": {"اریتمی", "آریتمی"},
    "hypertension": {"هایپرتانسیون", "پرفشاری"},
    "hypotension": {"هیپوتانسیون"},
    "hypoglycemia": {"هیپوگلیسمی"},
    "hyperglycemia": {"هیپرگلیسمی"},
    "ketoacidosis": {"کتواسیدوز"},
    "dka": {"dka"},
    "hba1c": {"hba1c"},
    "ldl": {"ldl"},
    "ldl-c": {"ldl-c", "ldl"},
    "hdl": {"hdl"},
    "crcl": {"crcl"},
    "pth": {"pth"},
    "acth": {"acth"},
    "tsh": {"tsh"},
    "t3": {"t3"},
    "t4": {"t4"},
    "stimulation": {"تحریک"},
    "manifestations": {"تظاهرات"},
    "manifestation": {"تظاهر"},
    "clinical": {"بالینی"},
    "concentric": {"هم مرکز", "هم‌مرکز"}
}

# Unify SPECIFIC_MEDICAL_TERMS with BILINGUAL_MEDICAL_CONCEPTS:
# Strictly filters out any generic Persian words, ensuring all ~240+ medical terms are actively evaluated
UNIFIED_SPECIFIC_MEDICAL_TERMS = {}
for en_term, fa_set in SPECIFIC_MEDICAL_TERMS.items():
    en_norm = en_term.lower().strip()
    clean_fa = set()
    for fa_item in fa_set:
        for t in extract_tokens([fa_item]):
            if t not in NORMALIZED_GENERIC_PERSIAN_WORDS:
                clean_fa.add(t)
    if clean_fa:
        UNIFIED_SPECIFIC_MEDICAL_TERMS[en_norm] = clean_fa

for en_k, fa_set in BILINGUAL_MEDICAL_CONCEPTS.items():
    en_norm = en_k.lower().strip()
    clean_fa = set()
    for fa_item in fa_set:
        for t in extract_tokens([fa_item]):
            if t not in NORMALIZED_GENERIC_PERSIAN_WORDS:
                clean_fa.add(t)
    if clean_fa:
        UNIFIED_SPECIFIC_MEDICAL_TERMS.setdefault(en_norm, set()).update(clean_fa)

# Routine academic and conversational English prose stopwords (verbs, adverbs, connectors, fillers)
# These words MUST NOT inflate the denominator of the Cross-Lingual Concept Recall Gate.
ENGLISH_PROSE_STOPWORDS = {
    # Dense OCR run-together errors & academic verbs
    "andpancreaticduct", "commonbileduct", "anterorvew", "underlyingorganicproblemissuspected",
    "able", "clearly", "good", "solve", "elucidate", "describe", "describing", "described",
    "list", "listing", "listed", "explain", "explaining", "explained",
    # Auxiliary & Modal Verbs
    "can", "cannot", "cant", "could", "couldnt", "will", "wont", "would", "wouldnt",
    "shall", "should", "shouldnt", "may", "might", "must", "ought",
    "have", "has", "had", "having", "were", "being",
    # Routine Academic Prose Verbs & Inflections
    "provide", "provides", "provided", "providing",
    "replace", "replaces", "replaced", "replacing",
    "direct", "directs", "directed", "directing",
    "require", "requires", "required", "requiring",
    "occur", "occurs", "occurred", "occurring",
    "include", "includes", "included", "including",
    "contain", "contains", "contained", "containing",
    "involve", "involves", "involved", "involving",
    "show", "shows", "showed", "shown", "showing",
    "demonstrate", "demonstrates", "demonstrated", "demonstrating",
    "indicate", "indicates", "indicated", "indicating",
    "suggest", "suggests", "suggested", "suggesting",
    "lead", "leads", "led", "leading",
    "cause", "causes", "caused", "causing",
    "result", "results", "resulted", "resulting",
    "allow", "allows", "allowed", "allowing",
    "follow", "follows", "followed", "following",
    "perform", "performs", "performed", "performing",
    "present", "presents", "presented", "presenting",
    "determine", "determines", "determined", "determining",
    "evaluate", "evaluates", "evaluated", "evaluating",
    "maintain", "maintains", "maintained", "maintaining",
    "produce", "produces", "produced", "producing",
    "develop", "develops", "developed", "developing",
    "affect", "affects", "affected", "affecting",
    "remain", "remains", "remained", "remaining",
    "exist", "exists", "existed", "existing",
    "need", "needs", "needed", "needing",
    "use", "uses", "used", "using",
    "give", "gives", "given", "giving",
    "take", "takes", "took", "taken", "taking",
    "make", "makes", "made", "making",
    "become", "becomes", "became", "becoming",
    "appear", "appears", "appeared", "appearing",
    "carry", "carries", "carried", "carrying",
    "bring", "brings", "brought", "bringing",
    "see", "sees", "saw", "seen", "seeing",
    "ensure", "ensures", "ensured", "ensuring",
    "achieve", "achieves", "achieved", "achieving",
    "consider", "considers", "considered", "considering",
    "identify", "identifies", "identified", "identifying",
    "describe", "describes", "described", "describing",
    "refer", "refers", "referred", "referring",
    "depend", "depends", "depended", "depending",
    "relate", "relates", "related", "relating",
    "act", "acts", "acted", "acting",
    "help", "helps", "helped", "helping",
    "serve", "serves", "served", "serving",
    "apply", "applies", "applied", "applying",
    "start", "starts", "started", "starting",
    "stop", "stops", "stopped", "stopping",
    "begin", "begins", "began", "beginning",
    "end", "ends", "ended", "ending",
    "continue", "continues", "continued", "continuing",
    "increase", "increases", "increased", "increasing",
    "decrease", "decreases", "decreased", "decreasing",
    "elevate", "elevates", "elevated", "elevating",
    "reduce", "reduces", "reduced", "reducing",
    "alter", "alters", "altered", "altering",
    "change", "changes", "changed", "changing",
    # Connectors, Adverbs, Prepositions & Fillers
    "when", "where", "while", "whereas", "whether", "which", "what", "whatever",
    "whose", "who", "whom", "why", "how", "however",
    "because", "since", "although", "though", "despite", "unless",
    "under", "above", "below", "behind", "beyond", "between", "among", "across",
    "during", "before", "after", "through", "throughout", "toward", "towards",
    "within", "without", "upon", "onto", "against",
    "enough", "capacity", "losses", "loss", "circumstances", "manner", "way",
    "almost", "nearly", "approximately", "about", "around",
    "often", "frequently", "usually", "rarely", "seldom", "never", "always",
    "mostly", "largely", "mainly", "primarily", "secondarily",
    "partially", "completely", "entirely", "totally",
    "very", "quite", "rather", "extremely", "fairly",
    "more", "most", "less", "least", "fewer", "few", "many", "much", "several",
    "all", "any", "some", "each", "every", "both", "either", "neither", "none",
    "other", "others", "another", "such", "same", "different", "similar",
    "first", "second", "third", "last", "next", "previous", "former", "latter",
    "early", "late", "initial", "subsequent", "eventual",
    "high", "low", "higher", "lower", "highest", "lowest",
    "large", "small", "larger", "smaller", "great", "greater",
    "general", "common", "typical", "atypical", "various", "certain",
    "specific", "particular", "overall", "total", "average",
    "due", "owing", "thanks", "according", "based",
    "further", "furthermore", "moreover", "additionally", "besides",
    "therefore", "thus", "hence", "consequently", "accordingly",
    "instead", "otherwise", "indeed", "namely",
    "true", "false", "yes", "no", "not", "non",
    "well", "better", "best", "worse", "worst",
    "likely", "unlikely", "probable", "possible", "impossible",
    "level", "levels", "status", "condition", "conditions", "state", "states",
    "type", "types", "form", "forms", "group", "groups", "class", "classes",
    "case", "cases", "example", "examples", "note", "notes", "point", "points",
    "summary", "overview", "intro", "introduction", "conclusion", "review", "discussion",
    "definition", "feature", "features", "aspect", "aspects",
    "step", "steps", "stage", "stages", "phase", "phases",
    "rate", "rates", "ratio", "ratios", "amount", "amounts", "number", "numbers",
    "source", "sources", "target", "targets", "area", "areas", "part", "parts",
    "time", "times", "period", "periods", "day", "days", "week", "weeks", "month", "months", "year", "years",
    "country", "countries", "origin", "origins", "frequent", "frequently", "frequency",
    "population", "populations", "society", "societies", "world", "developed", "developing",
    "decade", "decades", "century", "centuries", "prevalence", "permanent", "transient",
    # Routine Clinical Descriptors, Academic Verbs & Diagnostic Stopwords
    "define", "defines", "defined", "defining", "definition", "definitions",
    "older", "younger", "elderly", "aged", "age", "ages",
    "appropriate", "appropriately", "inappropriate", "inappropriately",
    "complication", "complications",
    "management", "manage", "managed", "managing",
    "treatment", "treatments", "treat", "treated", "treating",
    "presentation", "presentations",
    "finding", "findings",
    "investigation", "investigations", "investigate", "investigated", "investigating",
    "assessment", "assessments", "assess", "assessed", "assessing",
    "evaluation", "evaluations",
    "examination", "examinations", "exam", "exams",
    "indication", "indications", "contraindication", "contraindications",
    "factor", "factors", "risk", "risks",
    "recommendation", "recommendations", "recommend", "recommended", "recommending",
    "guideline", "guidelines",
    "criteria", "criterion",
    "approach", "approaches",
    "history", "physical",
    "major", "minor", "mild", "moderate", "severe",
    "test", "tests", "testing", "tested",
    "therapy", "therapies", "therapeutic",
    # Roman Numerals & List Enumerators
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"
}

def extract_substantive_tokens(text_or_lines: Union[str, List[str]], max_stem_len: Optional[int] = None) -> Set[str]:
    """
    Extracts substantive medical concepts, scientific entities, formulas, dosages,
    and acronyms, while strictly filtering out routine English prose words, verbs,
    adverbs, and connectors.
    Ensures that general English prose translated into fluent Persian does not
    artificially inflate the denominator of the Cross-Lingual Concept Recall Gate.
    """
    raw_toks = extract_tokens(text_or_lines, max_stem_len=max_stem_len)
    substantive = set()
    for tok in raw_toks:
        tok_lower = tok.lower()
        # Always preserve if it is in unified specific medical terms or pharma interventions
        if tok_lower in UNIFIED_SPECIFIC_MEDICAL_TERMS or tok_lower in PERSIAN_PHARMA_INTERVENTIONS:
            substantive.add(tok)
            continue
        # Always preserve dosages, percentages, measurements
        if re.search(r'\d+(?:\.\d+)?(?:%|mg|mcg|μg|g|kg|ml|l|mmhg|mmol|meq|iu|u|bpm)', tok_lower):
            substantive.add(tok)
            continue
        # Always preserve chemical formulas with sub/superscript or Greek/ion notations
        if re.search(r'[α-ωΑ-Ω²³⁺⁻₀-₉]', tok):
            substantive.add(tok)
            continue
        # Always preserve hyphenated/slashed compounds (IGFBP-3, TNF-α, T3/T4, Gs-α)
        if '-' in tok or '/' in tok:
            substantive.add(tok)
            continue
        # Filter out routine English prose stopwords
        if tok_lower in ENGLISH_PROSE_STOPWORDS or tok_lower in STOPWORDS:
            continue
        # Preserve clinical/medical entities or domain acronyms
        substantive.add(tok)
    return substantive


# Common recognized clinical acronyms, Latin binomials, and dosage abbreviations (case-insensitive set)
ALLOWED_CLINICAL_ACRONYMS = {
    "hba1c", "maltoma", "mrna", "trna", "rrna", "cd4", "cd8", "iga", "igg", "igm", "ige",
    "h.pylori", "h. pylori", "e.coli", "e. coli", "c.difficile", "c. difficile",
    "nsaids", "nsaid", "dmards", "snris", "ssris", "acei", "arbs", "ppis", "t3", "t4", "ft3", "ft4", "pth",
    "pud", "gerd", "ppi", "egd", "ubt", "sat", "rut", "fd", "pds", "eps", "zes", "goo", "tca", "tcas",
    "avp", "dic", "siadh", "tsh", "acth", "men1", "men2", "copd", "cad", "chd", "ckd", "aki",
    "dka", "hhs", "sle", "ra", "ibd", "uc", "cd", "nafld", "nash", "hcv", "hbv", "hiv",
    "cox-1", "cox-2", "cox1", "cox2", "pcab", "p-cab", "dapt", "bid", "qid", "tid", "otc",
    "gej", "z-line", "dst", "ogtt", "bap", "dhea", "dheas", "shbg", "fsh", "lh", "prl", "gh",
    "igf-1", "igf1", "gnrh", "crh", "trh", "cbc", "bun", "cr", "alt", "ast", "ldl", "hdl",
    "ecg", "ekg", "cxr", "ct", "mri", "us", "pet",
    "hbsag", "anti-hbc", "anti-hbs", "hbeag", "anti-hbe", "hbcag", "anti-hcv", "anti-hav", "anti-hdv", "anti-hev",
    "hbs", "hbc", "hbe", "mirna", "sirna", "cd20", "cd3", "tnf-a", "tnf-alpha", "il-1", "il-6"
}
RECOGNIZED_ACRONYMS = ALLOWED_CLINICAL_ACRONYMS

# Routine prose words, verbs, descriptors that must NEVER be parenthesized alone
STRICTLY_ROUTINE_SINGLE_WORDS = {
    "define", "defines", "defined", "defining", "definition", "definitions",
    "older", "younger", "elderly", "aged", "age", "ages",
    "smoke", "smoking", "smoker", "smokers",
    "appropriate", "appropriately", "inappropriate", "inappropriately",
    "testing", "tested", "test", "tests",
    "treatment", "treatments", "treat", "treated", "treating",
    "management", "manage", "managed", "managing",
    "complication", "complications",
    "stomach", "duodenum", "duodenal", "mucosal", "mucosa", "defect", "defects",
    "ulcer", "ulcers", "peptic", "gastric", "dyspepsia", "weight", "loss", "pain",
    "bleeding", "hemorrhage", "perforation", "obstruction", "nausea", "vomiting",
    "feature", "features", "finding", "findings", "risk", "risks", "factor", "factors",
    "common", "commonly", "general", "generally", "typical", "atypical",
    "initial", "initially", "subsequent", "subsequently", "presentation", "presentations",
    "investigation", "investigations", "evaluation", "evaluations", "assessment", "assessments",
    "examination", "examinations", "exam", "exams", "history", "physical",
    "primary", "secondary", "tertiary", "acute", "chronic", "benign", "malignant",
    "cardia", "bloating", "indigestion", "anorexia", "alarm",
    "early", "late", "prostatic",
}
DISALLOWED_PROSE_WORDS = STRICTLY_ROUTINE_SINGLE_WORDS | {"satiety"}

_CLINICAL_MULTIWORD_SUFFIXES = (
    "itis", "osis", "emia", "pathy", "oma", "plasia", "thermia",
    "ectomy", "otomy", "scopy", "algia", "megaly", "thyroidism",
    "parathyroidism", "tension", "glycemia", "natremia", "kalemia",
)

_CLINICAL_MULTIWORD_HEADS = {
    "pancreatitis", "hyperparathyroidism", "hyperplasia", "hyperthermia",
    "ulcer", "disease", "syndrome", "satiety", "dyspepsia", "hemorrhage",
    "perforation", "obstruction", "anorexia", "gastritis", "esophagitis",
    "cirrhosis", "hepatitis", "cholangitis", "cholecystitis", "appendicitis",
    "diverticulitis", "colitis", "stenosis", "insufficiency", "failure",
    "carcinoma", "adenoma", "lymphoma", "sarcoma", "melanoma", "leukemia",
}


def is_valid_clinical_acronym(w: str) -> bool:
    """Return True only for genuine clinical/serological/gene acronyms, not ordinary TitleCase words."""
    if not SEROLOGY_ACRONYM_PATTERN.match(w):
        return False
    w_lower = w.lower().strip(".")
    if w_lower in ALLOWED_CLINICAL_ACRONYMS:
        return True
    if w_lower.startswith("anti-"):
        return True
    if sum(1 for c in w if c.isupper()) >= 2:
        return True
    if re.search(r'[A-Za-z]', w) and re.search(r'\d', w):
        return True
    return False


EPONYM_ANATOMICAL_PATTERN = re.compile(
    r"""^[A-Z][a-z]+(?:'[a-z]+)?(?:\s+(?:of|and|the|de|la|von)\s+[A-Z][a-z]+(?:'[a-z]+)?|\s+[A-Z][a-z]+(?:'[a-z]+)?|\s+(?:cells?|veins?|arter(?:y|ies)|ducts?|zones?|tracts?|spaces?|canals?|sinusoids?|lobules?|cords?|plates?|patches?|rings?|nodes?|folds?|complex(?:es)?|system|syndrome|barrier|triad|sheath|body|bodies|corpuscle|corpuscles|fiber|fibers))+$"""
)

MEASUREMENT_RANGE_PATTERN = re.compile(
    r'^(?:[><≤≥±~≈]?\s*\d+(?:\.\d+)?(?:\s*(?:to|\-|–)\s*\d+(?:\.\d+)?)?\s*(?:mg|mcg|μg|g|gm|kg|ml|l|mmhg|mmol|meq|iu|u|bpm|%|cm|mm|yo|year-old|years?|months?|days?|hours?|h|min|sec)|\d+\s+in\s+[\d,]+|\d+:\d+|p\s*[<>=><≤≥]\s*\d+(?:\.\d+)?|Grade\s+[A-Za-z0-9]+|Stage\s+[A-Za-z0-9]+|Type\s+[A-Za-z0-9]+|Class\s+[A-Za-z0-9]+|Score\s+[A-Za-z0-9]+|[IVXLCDM]+|[><≤≥±~≈]?\s*\d+(?:\.\d+)?)$',
    re.IGNORECASE
)

SEROLOGY_ACRONYM_PATTERN = re.compile(
    r'^(?:Anti\-)?[A-Za-z0-9\+\-]{2,12}$'
)


def is_allowed_parenthetical(p_str: str) -> bool:
    """
    Validates whether an English parenthetical substring within translated slide bullets
    or lecture narrative is an allowable clinical abbreviation, dosage/number, or specific medical entity,
    or an un-translated routine English word (e.g. '(Define)', '(Older age)', '(Smoking)').
    
    Supports:
    1. Numerical measurement ranges and units (e.g. '1400-1600 g', '1400 to 1600 gm', '10 mg', '0.5-2%')
    2. Medical eponyms and proper anatomical noun phrases (e.g. 'Space of Disse', 'Canal of Hering', 'Portal vein', 'Kupffer cells')
    3. Mixed-case serological and viral acronyms (e.g. 'HBsAg', 'Anti-HBc', 'Anti-HBs', 'HBeAg', 'Anti-HCV', 'mRNA', 'IgG')
    4. Approved pharmacological agents and medical dictionary entities
    """
    clean = p_str.strip()
    if not clean:
        return True

    # 1. Pure numbers, units, ranges, clinical stages
    if MEASUREMENT_RANGE_PATTERN.match(clean):
        return True

    en_words = re.findall(r'[A-Za-z0-9\.\-]+', clean)
    if not en_words:
        return True

    en_lowers = [w.lower().strip('.') for w in en_words]

    # Single-word routine prose check
    if len(en_words) == 1:
        if en_lowers[0] in DISALLOWED_PROSE_WORDS:
            return False
    else:
        # Multi-word: reject immediately if ALL words are routine prose/stopwords (e.g. 'Older age', 'Mucosal defect')
        routine_or_stop = STRICTLY_ROUTINE_SINGLE_WORDS | ENGLISH_PROSE_STOPWORDS
        if all(wl in routine_or_stop for wl in en_lowers):
            return False
        # Allow 2-4 word clinical diagnosis/syndrome noun phrases
        has_clinical_term = any(
            wl in UNIFIED_SPECIFIC_MEDICAL_TERMS
            or wl in SPECIFIC_MEDICAL_TERMS
            or wl in PERSIAN_PHARMA_INTERVENTIONS
            or wl in ALLOWED_CLINICAL_ACRONYMS
            or wl in _CLINICAL_MULTIWORD_HEADS
            or wl.endswith(_CLINICAL_MULTIWORD_SUFFIXES)
            for wl in en_lowers
        )
        if 2 <= len(en_words) <= 4 and has_clinical_term:
            return True

    # 2. Medical eponyms and proper anatomical noun phrases (e.g. Space of Disse, Kupffer cells)
    if EPONYM_ANATOMICAL_PATTERN.match(clean):
        return True

    # 3. Check each word against allowed categories
    for w in en_words:
        w_lower = w.lower().strip('.')
        if not re.search(r'[A-Za-z]', w):
            continue
        if w_lower in ALLOWED_CLINICAL_ACRONYMS or clean.lower() in ALLOWED_CLINICAL_ACRONYMS:
            continue
        # Strict serology / viral / molecular acronyms (requires >=2 uppercase, Anti-, or digit+letter)
        if is_valid_clinical_acronym(w):
            continue
        # Recognized gene symbol
        if re.fullmatch(r'^[A-Z0-9]{2,8}$', w) or w in {"Ret", "Ras", "Myc", "Fos", "Jun"}:
            continue
        # Approved pharmacological drug or specific entity in dictionary
        if (w_lower in PERSIAN_PHARMA_INTERVENTIONS or 
            w_lower in PERSIAN_PHARMA_INTERVENTIONS.values() or 
            w_lower in UNIFIED_SPECIFIC_MEDICAL_TERMS or 
            w_lower in SPECIFIC_MEDICAL_TERMS):
            continue
        # If it doesn't match any allowed category, it's unapproved English prose!
        return False

    return True


def clean_lecture_parentheses(text: str) -> str:
    """
    Sanitizes Track 1 spoken lecture narrative by automatically removing
    redundant English dictionary translation parentheses for routine words,
    organs, symptoms, and descriptors (e.g. 'کاردیا (Cardia)', 'خوش‌خیم (Benign)',
    'نفخ (Bloating)', 'سوءهاضمه (Indigestion)'), while strictly preserving
    valid clinical acronyms, dosages, measurements, and Latin abbreviations
    (e.g. '(PUD)', '(PPI)', '(EGD)', '(H. pylori)', '(NSAIDs)', '(bid)').
    """
    if not text or not isinstance(text, str):
        return text or ""
        
    def filter_func(match):
        raw = match.group(1).strip()
        if is_allowed_parenthetical(raw):
            return f"({raw})"
        return ""
        
    cleaned = re.sub(r'\(([A-Za-z0-9\s\.\-\/\+\=]{2,})\)', filter_func, text)
    cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
    cleaned = re.sub(r'\s+([:،\.؛])', r'\1', cleaned)
    return cleaned.strip()


def split_structured_lead(text: str) -> tuple[str, str]:
    """
    Extracts structured lead-in (up to first colon) from a paragraph.
    Matches:
    - Emoji + Markdown bold lead: 🚨 **Lead**: Body
    - Markdown bold lead: **Lead**: Body
    - Emoji lead: 🚨 دیسفاژی پیشرونده: Body
    - Numbered lead: ۱. سد موکوسی: Body or 1. سد موکوسی: Body
    - Short descriptive lead (<= 15 words, <= 80 chars) ending in ':'
    Returns (lead, body). If no lead is present, returns ("", text).
    """
    if not text:
        return "", ""
    t = text.strip()

    # 0. Emoji + Markdown bold lead: 🚨 **Lead**: Body
    m_emoji_bold = re.match(r'^([🚨⚠️📌💡❓🩺💊🔬🔍])\s*\*\*(.*?)\*\*[:\s]*(.*)$', t)
    if m_emoji_bold:
        emoji = m_emoji_bold.group(1)
        lead_txt = re.sub(r'[*#_]', '', m_emoji_bold.group(2)).strip()
        body = re.sub(r'^\*+\s*', '', m_emoji_bold.group(3)).strip()
        if not lead_txt.endswith(':'):
            lead_txt += ':'
        return f"{emoji} {lead_txt}", body

    # 1. Markdown bold lead: **Lead**: Body
    m_bold = re.match(r'^\*\*(.*?)\*\*[:\s]*(.*)$', t)
    if m_bold:
        lead = re.sub(r'[*#_]', '', m_bold.group(1)).strip()
        if not lead.endswith(':'):
            lead += ':'
        body = re.sub(r'^\*+\s*', '', m_bold.group(2)).strip()
        return lead, body

    # 2. Emoji lead: 🚨 دیسفاژی: Body
    m_emoji = re.match(r'^([🚨⚠️📌💡❓🩺💊🔬🔍]\s*[^:\n]{2,80}:)\s*(.*)$', t)
    if m_emoji:
        lead = re.sub(r'[*#_]', '', m_emoji.group(1)).strip()
        body = re.sub(r'^\*+\s*', '', m_emoji.group(2)).strip()
        return lead, body

    # 3. Numbered lead: ۱. سد موکوسی: Body or 1. سد موکوسی: Body
    m_num = re.match(r'^([۰-۹0-9]+[\.\)]\s*[^:\n]{2,80}:)\s*(.*)$', t)
    if m_num:
        lead = re.sub(r'[*#_]', '', m_num.group(1)).strip()
        body = re.sub(r'^\*+\s*', '', m_num.group(2)).strip()
        return lead, body

    # 4. Short plain lead ending in ':' (up to 15 words and 80 chars)
    if ':' in t and not t.startswith('http'):
        parts = t.split(':', 1)
        lead_cand = parts[0].strip()
        if len(lead_cand.split()) <= 15 and len(lead_cand) <= 80:
            lead = re.sub(r'[*#_]', '', lead_cand).strip() + ':'
            body = re.sub(r'^\*+\s*', '', parts[1]).strip()
            return lead, body

    return "", t


def evaluate_concept_overlap(raw_tokens: Set[str], trans_tokens: Set[str], trans_text: str) -> Set[str]:
    """
    Evaluates semantic and cross-lingual concept recall from raw slide tokens into translated text.
    Enforces Concept/Phrase-level Equivalence:
    - Direct English/ASCII token match is accepted.
    - Specific Persian medical synonyms (strictly non-generic) are accepted.
    - Multi-word concept phrases are accepted if the multi-word phrase occurs in trans_text.
    - GENERIC Persian words (کاهش, افزایش, فشار, قلب, کبد, تیروئید, etc.) CANNOT by themselves
      constitute evidence for any medical concept!
    """
    common = set()
    norm_text = " " + normalize_persian_text(trans_text) + " "

    # 1. Multi-word phrase matching
    for en_tuple, fa_phrases in BILINGUAL_CONCEPT_PHRASES.items():
        intersecting = set(en_tuple).intersection(raw_tokens)
        if intersecting:
            for phrase in fa_phrases:
                p_norm = normalize_persian_text(phrase)
                if p_norm and p_norm in norm_text:
                    common.update(intersecting)
                    break

    # 2. Specific medical terms (strictly non-generic, unified across BILINGUAL_MEDICAL_CONCEPTS)
    for rt in raw_tokens:
        if rt in common:
            continue
        # Direct ASCII / token intersection
        if rt in trans_tokens:
            common.add(rt)
            continue
        # Check unified specific medical terms (strictly excluding GENERIC_PERSIAN_WORDS)
        syns = UNIFIED_SPECIFIC_MEDICAL_TERMS.get(rt, set())
        if syns and syns.intersection(trans_tokens):
            common.add(rt)

    return common

EXPANDED_BILINGUAL_EN_TO_FA = {}
EXPANDED_BILINGUAL_FA_TO_EN = {}

for en_term, fa_tokens in UNIFIED_SPECIFIC_MEDICAL_TERMS.items():
    en_toks = extract_tokens([en_term])
    val_fa_toks = {f for f in fa_tokens if f not in NORMALIZED_GENERIC_PERSIAN_WORDS}
    for et in en_toks:
        if et not in EXPANDED_BILINGUAL_EN_TO_FA:
            EXPANDED_BILINGUAL_EN_TO_FA[et] = set()
        EXPANDED_BILINGUAL_EN_TO_FA[et].update(val_fa_toks)
    for ft in val_fa_toks:
        if ft not in EXPANDED_BILINGUAL_FA_TO_EN:
            EXPANDED_BILINGUAL_FA_TO_EN[ft] = set()
        EXPANDED_BILINGUAL_FA_TO_EN[ft].update(en_toks)

for fa_drug, en_drug in PERSIAN_PHARMA_INTERVENTIONS.items():
    fa_toks = extract_tokens([fa_drug])
    en_toks = extract_tokens([en_drug])
    for et in en_toks:
        if et not in EXPANDED_BILINGUAL_EN_TO_FA:
            EXPANDED_BILINGUAL_EN_TO_FA[et] = set()
        EXPANDED_BILINGUAL_EN_TO_FA[et].update(fa_toks)
    for ft in fa_toks:
        if ft not in EXPANDED_BILINGUAL_FA_TO_EN:
            EXPANDED_BILINGUAL_FA_TO_EN[ft] = set()
        EXPANDED_BILINGUAL_FA_TO_EN[ft].update(en_toks)

REVERSE_BILINGUAL_CONCEPTS = EXPANDED_BILINGUAL_FA_TO_EN

def expand_bilingual_concepts(tokens: Set[str]) -> Set[str]:
    """Expands a set of tokens strictly with specific, non-generic bilingual equivalents."""
    expanded = set(tokens)
    for tok in tokens:
        tl = tok.lower()
        if tl in EXPANDED_BILINGUAL_EN_TO_FA:
            expanded.update(EXPANDED_BILINGUAL_EN_TO_FA[tl])
        if tl in EXPANDED_BILINGUAL_FA_TO_EN:
            expanded.update(EXPANDED_BILINGUAL_FA_TO_EN[tl])
    return expanded

PHARMA_SYNONYMS = {
    "propylthiouracil": {"ptu", "propylthiouracil"},
    "aspirin": {"asa", "aspirin", "acetylsalicylic"},
    "hydrochlorothiazide": {"hctz", "hydrochlorothiazide", "thiazide"},
    "heparin": {"heparin", "ufh", "lmwh", "enoxaparin"},
    "warfarin": {"warfarin", "coumadin"},
    "furosemide": {"furosemide", "lasix"},
    "metformin": {"metformin", "glucophage"},
    "levothyroxine": {"levothyroxine", "lt4", "l-t4", "synthroid"},
    "methimazole": {"methimazole", "mmi", "tapazole"},
    "omeprazole": {"omeprazole", "ppi"},
    "pantoprazole": {"pantoprazole", "ppi"},
}


def is_ceremonial_slide(slide_item: dict) -> bool:
    """
    Robust detection of ceremonial/non-academic slides (Bismillah, salawat, thanks, welcome)
    with contextual safeguards against false positives in clinical texts.
    """
    if not slide_item or not isinstance(slide_item, dict):
        return False
    if slide_item.get("is_ceremonial"):
        return True
    
    corpus = ""
    if "title_fa" in slide_item:
        corpus += " " + str(slide_item.get("title_fa", ""))
    if "title_en" in slide_item:
        corpus += " " + str(slide_item.get("title_en", ""))
    if "text_lines" in slide_item:
        corpus += " " + " ".join(str(l) for l in slide_item.get("text_lines", []))
    if "bullets" in slide_item:
        for b in slide_item.get("bullets", []):
            if isinstance(b, dict):
                corpus += " " + str(b.get("lead", "")) + " " + str(b.get("text") or b.get("body") or "")
            elif isinstance(b, (tuple, list)):
                corpus += " " + " ".join(str(x) for x in b)
            else:
                corpus += " " + str(b)
                
    norm_corpus = normalize_persian_text(corpus).lower().strip()
    if not norm_corpus:
        return False

    # Distinct ceremonial phrases with low clinical ambiguity
    ceremonial_phrases = [
        "بسم الله", "بسم‌الله", "صلوات", "اللهم صل", "صل علی", "صلوا", "ادای احترام",
        "شهدای", "تشکر و قدردانی", "با تشکر", "سپاسگزاری", "پایان جلسه", "پایان ارائه",
        "پایان اسلاید", "خوش آمدید", "خوش‌آمدید", "پرسش و پاسخ", "سوال و جواب",
        "welcome", "thank you", "thanks for", "any questions", "any question", "q&a"
    ]
    if any(phrase in norm_corpus for phrase in ceremonial_phrases):
        return True

    # High-ambiguity single words only trigger if the slide is very short (< 10 words)
    words = norm_corpus.split()
    if len(words) < 10:
        short_markers = ["تشکر", "تقدیم", "پایان", "thanks"]
        if any(marker in words or marker in norm_corpus for marker in short_markers):
            return True

    return False

DEFAULT_CHUNK_LENGTH_SEC = 540
REF_NOTE_SUPPRESSION_WORD_THRESHOLD = 50

def validate_cross_reference(cross_ref_entry: Union[dict, str], current_slide_num: Optional[int] = None, available_slide_nums: Optional[Set[int]] = None) -> tuple[bool, str]:
    """
    Canonical structural cross-reference validator:
    Strictly requires structured dictionary objects: {"target_slide": int, "reason": str}.
    Rejects text strings, bare emojis, or references to non-existent slides.
    Returns: (is_valid: bool, error_reason: str)
    """
    if isinstance(current_slide_num, (set, list, tuple)) and available_slide_nums is None:
        available_slide_nums = set(current_slide_num)
        current_slide_num = None

    if isinstance(cross_ref_entry, dict):
        tgt = cross_ref_entry.get("target_slide")
        reason = cross_ref_entry.get("reason") or cross_ref_entry.get("note", "")
        if tgt is None:
            return False, "Structural cross-reference dictionary missing required 'target_slide' key."
        try:
            tgt_int = int(tgt)
        except (ValueError, TypeError):
            return False, f"Invalid 'target_slide' format (must be integer): {tgt}"
        if available_slide_nums is not None:
            if tgt_int not in available_slide_nums:
                return False, f"Referenced target slide {tgt_int} does not exist in presentation."
        elif tgt_int < 1:
            return False, f"Referenced target slide {tgt_int} must be positive."
        if not isinstance(reason, str) or not reason.strip():
            return False, f"Structural cross-reference to Slide {tgt_int} must include a non-empty 'reason' or 'note'."
        return True, ""
        
    elif isinstance(cross_ref_entry, str):
        return False, (f"Text string cross-reference rejected: '{cross_ref_entry}'. "
                       "Cross-references must be structured dictionaries: {'target_slide': int, 'reason': str}.")
        
    return False, f"Unsupported cross-reference type: {type(cross_ref_entry).__name__}"

def extract_clinical_facts(text: str) -> dict:
    """
    Extracts structured clinical facts:
    - percentages (e.g. 7%, 10%, ۱۰٪, ۷ درصد, 0.5-2%)
    - dosages & medical quantities (e.g. 25 mg, 500mg, 10 mcg, 2 gr)
    - lab values & vitals (e.g. 120/80 mmHg, 120 mmHg, 37 C, 5.5 mmol/L)
    - numeric ranges (e.g. 5-10, 5 الی 10, 2 تا 4, 0.5-2)
    - epidemiological ratios & prevalences (e.g. 5 in 10000, 3 in 10000, 2 in 10000, 5 در 10000)
    - significant clinical numbers (>= 2 digits)
    """
    if not text:
        return {
            "percentages": set(),
            "dosages": set(),
            "lab_values": set(),
            "ranges": set(),
            "ratios": set(),
            "cohort_ages": set(),
            "numbers": set(),
            "inequalities": set(),
        }
        
    norm_text = sanitize_presentation_text(str(text))
    norm_text = norm_text.translate(COMBINED_DIGITS).lower()
    # Normalize Persian decimal separator '٫' -> '.'
    norm_text = norm_text.replace("\u066b", ".")
    # Normalize Persian decimal slash ONLY when preceded by non-digit and followed by 1-2 digits + unit/%
    norm_text = re.sub(
        r'(?<!\d)(\d{1,2})/(\d{1,2})(?=\s*(?:%|٪|درصد|mg|mcg|g|cm|mm|ml|iu|miu|ng|pg|mmol|meq|mosm|kg))',
        r'\1.\2',
        norm_text,
    )
    # Normalize digit-grouping commas (10,000 or 10،000 -> 10000)
    norm_text = re.sub(r'(?<=\d)[,\u060C](?=\d{3}(?!\d))', '', norm_text)
    # Safe thousand conversion (handles both 10 هزار -> 10000 and 10.5 هزار -> 10500)
    def _expand_hezar(m: re.Match) -> str:
        val = float(m.group(1)) * 1000
        return str(int(val)) if val.is_integer() else str(val)
    norm_text = re.sub(r'(\d+(?:\.\d+)?)\s*هزار', _expand_hezar, norm_text)

    # 0. Clinical Inequalities (<, >, <=, >= and Persian equivalents)
    inequalities: set = set()
    for op, val in re.findall(r'(<=|>=|≤|≥|<|>)\s*(\d+(?:\.\d+)?)', norm_text):
        op_norm = "<=" if op in ("<=", "≤") else (">=" if op in (">=", "≥") else op)
        inequalities.add(f"{op_norm} {val}")
    fa_ineq_map = [
        (r'(?:کمتر\s+یا\s+مساوی|مساوی\s+یا\s+کمتر|حداکثر)\s*(?:از\s*)?(\d+(?:\.\d+)?)', "<="),
        (r'(?:بیشتر\s+یا\s+مساوی|مساوی\s+یا\s+بیشتر|حداقل)\s*(?:از\s*)?(\d+(?:\.\d+)?)', ">="),
        (r'(?:کمتر\s+از|زیرِ?|پایین[\s\u200c]?تر\s+از)\s*(\d+(?:\.\d+)?)', "<"),
        (r'(?:بیشتر\s+از|بیش\s+از|بالایِ?|بالاتر\s+از|فراتر\s+از)\s*(\d+(?:\.\d+)?)', ">"),
    ]
    for pat, op_norm in fa_ineq_map:
        for val in re.findall(pat, norm_text):
            inequalities.add(f"{op_norm} {val}")
    
    # 1. Percentages
    pct_matches = re.findall(r'(\d+(?:\.\d+)?)\s*(?:%|٪|درصد)', norm_text)
    percentages = {f"{m}%" for m in pct_matches}
    
    # 2. Dosages & medical quantities (including clinical sizes cm/mm and weight-based dosing)
    dosage_pattern = (
        r'(\d+(?:\.\d+)?)\s*('
        r'mg/kg/day|mg/kg|mcg/kg/min|'
        r'mg|mcg|μg|µg|ug|g|gr|ml|cc|iu|meq|cm|mm|'
        r'میلی[\s\u200c]?گرم[\s\u200c]+بر[\s\u200c]+کیلوگرم|'
        r'میلی[\s\u200c]?گرم|میکروگرم|گرم|سی[\s\u200c]?سی|واحد|'
        r'سانتی[\s\u200c]?متر|سانتیمتر|میلی[\s\u200c]?متر|میلیمتر)'
    )
    dosages = set()
    for val, unit in re.findall(dosage_pattern, norm_text):
        unit_clean = unit.replace(" ", "").replace("\u200c", "")
        if unit_clean in ("میلیگرمبرکیلوگرم", "mg/kg"):
            norm_unit = "mg/kg"
        elif unit_clean == "mg/kg/day":
            norm_unit = "mg/kg/day"
        elif unit_clean == "mcg/kg/min":
            norm_unit = "mcg/kg/min"
        elif unit_clean in ("میلیگرم", "mg"):
            norm_unit = "mg"
        elif unit_clean in ("میکروگرم", "mcg", "μg", "µg", "ug"):
            norm_unit = "mcg"
        elif unit_clean in ("گرم", "g", "gr"):
            norm_unit = "g"
        elif unit_clean in ("سیسی", "ml", "cc"):
            norm_unit = "ml"
        elif unit_clean in ("واحد", "iu"):
            norm_unit = "iu"
        elif unit_clean in ("meq",):
            norm_unit = "meq"
        elif unit_clean in ("سانتیمتر", "cm"):
            norm_unit = "cm"
        elif unit_clean in ("میلیمتر", "mm"):
            norm_unit = "mm"
        else:
            norm_unit = unit_clean
        dosages.add(f"{val} {norm_unit}")
        
    # 3. Lab values & vitals (Blood pressure, temps, standard lab units)
    lab_values = set()
    # Blood pressure: 120/80 or 120 روی 80
    bp_matches = re.findall(r'(\d{2,3})\s*(?:/|روی)\s*(\d{2,3})(?:\s*mmhg|\s*میلی[\s‌]متر[\s‌]جیوه)?', norm_text)
    for sys_bp, dia_bp in bp_matches:
        lab_values.add(f"{sys_bp}/{dia_bp} mmhg")
        
    # Single lab units (expanded clinical units + Persian equivalents)
    lab_unit_pat = (
        r'(\d+(?:\.\d+)?)\s*('
        r'mmhg|mmol/l|meq/l|mg/dl|'
        r'miu/l|uiu/ml|µiu/ml|μiu/ml|'
        r'ng/ml|ng/dl|pg/ml|ug/dl|µg/dl|μg/dl|mcg/dl|'
        r'u/l|iu/l|g/dl|g/l|ml/min|mosm/kg|mosm/l|'
        r'kg/m2|kg/m²|mm/hr|ms\b|bpm\b|cells/µl|cells/μl|cells/ul|'
        r'میلی[\s\u200c]?گرم[\s\u200c]+بر[\s\u200c]+دسی[\s\u200c]?لیتر|'
        r'گرم[\s\u200c]+بر[\s\u200c]+دسی[\s\u200c]?لیتر|'
        r'میلی[\s\u200c]?اسمول|'
        r'میلی[\s\u200c]?لیتر[\s\u200c]+در[\s\u200c]+دقیقه|'
        r'°\s*c|c\b|درجه|سانتی[\s\u200c]?گراد)'
    )
    for val, unit in re.findall(lab_unit_pat, norm_text):
        u_clean = unit.replace(" ", "").replace("\u200c", "").replace("µ", "u").replace("μ", "u")
        if "c" == u_clean or "درجه" in u_clean or "سانتی" in u_clean or "°c" in u_clean:
            lab_values.add(f"{val} c")
        elif "میلیگرمبردسیلیتر" in u_clean:
            lab_values.add(f"{val} mg/dl")
        elif "گرمبردسیلیتر" in u_clean:
            lab_values.add(f"{val} g/dl")
        elif "میلیاسمول" in u_clean:
            lab_values.add(f"{val} mosm/kg")
        elif "میلیلیتررددقیقه" in u_clean or "میلیلیتردردقیقه" in u_clean:
            lab_values.add(f"{val} ml/min")
        elif u_clean == "kg/m²":
            lab_values.add(f"{val} kg/m2")
        elif u_clean == "mcg/dl":
            lab_values.add(f"{val} ug/dl")
        else:
            lab_values.add(f"{val} {u_clean}")
            
    # 4. Numeric clinical ranges (e.g. 5-10, 5 الی 10, 2 تا 4, 0.5-2)
    range_matches = re.findall(r'(?<!\w)(\d+(?:\.\d+)?)\s*(?:-|الی|تا)\s*(\d+(?:\.\d+)?)(?!\w)', norm_text)
    ranges = {f"{r1}-{r2}" for r1, r2 in range_matches if r1 != r2}

    # 5. Epidemiological ratios & prevalences (e.g. 5 in 10000, 3 in 10000, 2 in 10000, 1 in 100)
    ratio_pattern = r'(\d+(?:\.\d+)?)\s*(?:in|per|در|از|مورد در)\s*(?:هر\s*)?(\d{2,7})'
    ratios = set()
    for num, denom in re.findall(ratio_pattern, norm_text):
        ratios.add(f"{num} in {denom}")

    # 6. Cohort ages (e.g. 40-year-olds, 70 ساله, 40 سال)
    cohort_pattern = r'(?<![A-Za-z0-9])(\d{1,3})\s*(?:-|–|—)?\s*(?:year[\s\-]*olds?|سالگی|ساله|سال)(?![A-Za-z0-9])'
    cohort_ages = {f"{m} y/o" for m in re.findall(cohort_pattern, norm_text)}
    
    # 7. Significant epidemiological / population counts (>= 3 digits, e.g. 10000, 500)
    # Strictly exclude chemical formulas like 1,25(OH)2D, receptor notations, or hyphenated compounds
    clean_for_nums = re.sub(r'\d+,\d+\s*\([^\)]*\)[A-Za-z0-9]*', ' ', norm_text)
    clean_for_nums = re.sub(r'[A-Za-z0-9α-ωΑ-Ω²³⁺⁻₀-₉]+[-/][A-Za-z0-9α-ωΑ-Ω²³⁺⁻₀-₉]+', ' ', clean_for_nums)
    num_matches = re.findall(r'(?<![\w\.\-,/])(\d{3,7})(?![\w\.\-,/])', clean_for_nums)
    numbers = set(num_matches)
    
    return {
        "percentages": percentages,
        "dosages": dosages,
        "lab_values": lab_values,
        "ranges": ranges,
        "ratios": ratios,
        "cohort_ages": cohort_ages,
        "numbers": numbers,
        "inequalities": inequalities,
    }


def detect_inequality_polarity_reversals(
    raw_inequalities: Set[str],
    trans_inequalities: Set[str],
) -> tuple[List[str], List[str]]:
    """
    Detect inequality polarity reversals between raw and translated clinical facts.
    Returns (hard_reversals, soft_boundary_diffs):
    - hard_reversals: > / >= flipped to < / <= (or vice versa) for the same numeric cutoff.
    - soft_boundary_diffs: < vs <= or > vs >= boundary change for the same numeric cutoff.
    """
    hard_reversals: List[str] = []
    soft_diffs: List[str] = []
    if not raw_inequalities or not trans_inequalities:
        return hard_reversals, soft_diffs

    def _parse(ineq_set: Set[str]) -> dict[str, Set[str]]:
        by_val: dict[str, Set[str]] = {}
        for item in ineq_set:
            parts = item.split(maxsplit=1)
            if len(parts) == 2:
                op, v = parts
                try:
                    v_norm = str(float(v))
                except ValueError:
                    v_norm = v
                by_val.setdefault(v_norm, set()).add(op)
        return by_val

    raw_map = _parse(raw_inequalities)
    trans_map = _parse(trans_inequalities)

    for v_norm, r_ops in sorted(raw_map.items()):
        t_ops = trans_map.get(v_norm, set())
        if not t_ops:
            continue
        for r_op in sorted(r_ops):
            if r_op in t_ops:
                continue
            r_dir = ">" if r_op in (">", ">=") else "<"
            opp_ops = ("<", "<=") if r_dir == ">" else (">", ">=")
            same_dir_ops = (">", ">=") if r_dir == ">" else ("<", "<=")
            if any(o in t_ops for o in opp_ops) and not any(o in t_ops for o in same_dir_ops):
                matched_opp = next(o for o in opp_ops if o in t_ops)
                hard_reversals.append(f"raw '{r_op} {v_norm}' reversed to '{matched_opp} {v_norm}'")
            elif any(o in t_ops for o in same_dir_ops):
                matched_same = next(o for o in same_dir_ops if o in t_ops)
                soft_diffs.append(f"raw '{r_op} {v_norm}' shifted to '{matched_same} {v_norm}'")
    return hard_reversals, soft_diffs

def compare_clinical_facts(audio_facts: dict, slide_facts: dict) -> dict:
    """
    Compares clinical facts extracted from audio segments against slide spoken lecture.
    Distinguishes two tiers of omissions:
    1. Critical omissions: drug dosages and vital lab values (triggers hard ERROR in verifier)
    2. Advisory omissions: percentages, numeric ranges, clinical ratios, numbers (triggers WARNING in verifier)
    Returns comparison metrics and partitioned omission lists.
    """
    critical_omissions = []
    advisory_omissions = []
    
    # 1. Critical categories (Drug dosages, vital lab values)
    for cat in ("dosages", "lab_values"):
        aud_set = audio_facts.get(cat, set())
        sld_set = slide_facts.get(cat, set())
        missing = aud_set - sld_set
        for item in sorted(missing):
            critical_omissions.append(f"{cat.rstrip('s')}: {item}")
            
    # 2. Advisory categories (Percentages, ranges, ratios, numbers)
    for cat in ("percentages", "ranges", "ratios", "numbers"):
        aud_set = audio_facts.get(cat, set())
        sld_set = slide_facts.get(cat, set())
        missing = aud_set - sld_set
        for item in sorted(missing):
            critical_omissions_or_advisory = item if cat != "ratios" else f"ratio: {item}"
            advisory_omissions.append(f"{cat.rstrip('s')}: {item}")
            
    all_omissions = critical_omissions + advisory_omissions
    
    total_audio_facts = sum(len(audio_facts.get(k, set())) for k in ("dosages", "lab_values", "percentages", "ranges", "ratios", "numbers"))
    total_slide_facts = sum(len(slide_facts.get(k, set())) for k in ("dosages", "lab_values", "percentages", "ranges", "ratios", "numbers"))
    
    fact_recall = 1.0
    if total_audio_facts > 0:
        matched = total_audio_facts - len(all_omissions)
        fact_recall = max(0.0, matched / total_audio_facts)
        
    return {
        "total_audio_facts": total_audio_facts,
        "total_slide_facts": total_slide_facts,
        "critical_omissions": critical_omissions,
        "advisory_omissions": advisory_omissions,
        "omissions": all_omissions,
        "fact_recall": fact_recall
    }

def clean_markdown_text(text: str) -> str:
    """
    Cleans raw markdown artifacts (*, #, __) and template headings from text,
    normalizes LaTeX math notations into Unicode, and reflows soft-breaks
    into clean prose without internal newlines.
    """
    if not text:
        return ""
    text = sanitize_latex_math(str(text))
    # Strip template headers
    generic_header_re = re.compile(
        r'(?m)^#{1,6}\s*(?:بیانات استاد|تدریس استاد|تدریس کلاسی|بیانات کلاسی|متن پیاده\s*سازی|'
        r'پیاده\s*سازی صوت|قطعه\s*(?:\d+|اول|دوم|سوم|چهارم|پنجم|ششم|هفتم|هشتم|نهم|دهم)|'
        r'بخش\s*\d+|پارت\s*\d+|ترنسکریپت|جلسه\s*\d+|اسلاید\s*\d+)[\s:]*$', re.I
    )
    text = generic_header_re.sub('', text)
    # Strip header markers (#)
    text = re.sub(r'(?m)^#{1,6}\s+', '', text)
    # Strip bullet markers at line starts
    text = re.sub(r'(?m)^\s*[-*+•–—]\s+', '', text)
    # Strip bold / italic asterisks
    text = re.sub(r'[*#]', '', text)
    # Reflow newlines into single spaces
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def parse_inline_spans(text: str, default_bold: bool = False, default_italic: bool = False) -> List[dict]:
    """
    Parses a single line of text into inline text runs, extracting markdown bold (**...**)
    and italic (*...*), sanitizing LaTeX math notation to Unicode, stripping markdown symbols,
    and ensuring zero newlines in runs.
    """
    if not text:
        return []
    text = sanitize_latex_math(str(text))
    # Replace internal newlines with space
    text = text.replace('\r\n', ' ').replace('\n', ' ').replace('\r', ' ')
    text = re.sub(r'  +', ' ', text).strip()
    if not text:
        return []
        
    pattern = r'(\*\*.*?\*\*|__.*?__|\*[^\*\s][^\*]*?\*|(?<![\w/])_[^_\s][^_]*?_(?![\w/]))'
    raw_spans = re.split(pattern, text)
    runs = []
    for span in raw_spans:
        if not span:
            continue
        if (span.startswith('**') and span.endswith('**') and len(span) >= 4) or \
           (span.startswith('__') and span.endswith('__') and len(span) >= 4):
            content = span[2:-2]
            b, it = True, False
        elif (span.startswith('*') and span.endswith('*') and len(span) >= 2) or \
             (span.startswith('_') and span.endswith('_') and len(span) >= 2):
            content = span[1:-1]
            b, it = False, True
        else:
            content = span
            b, it = default_bold, default_italic
            
        # Strip any stray unparsed * or #
        clean_content = re.sub(r'[*#]', '', content)
        if clean_content:
            runs.append({'text': clean_content, 'bold': b, 'italic': it})
            
    return runs

def parse_markdown_blocks(text: Union[str, list, None]) -> List[dict]:
    """
    Parses raw spoken lecture or study text into structured semantic blocks:
    - Eliminates transcript template artifacts (e.g. '#### بیانات استاد:')
    - Identifies substantive markdown headings (level, text)
    - Groups consecutive single-newline lines into continuous prose paragraphs (no internal \\n)
    - Identifies bullet points with optional lead/body separation
    - Identifies numbered list items
    Returns list of dicts:
      {'type': 'heading', 'level': int, 'text': str}
      {'type': 'paragraph', 'text': str}
      {'type': 'bullet', 'lead': str, 'text': str}
      {'type': 'numbered', 'num': str, 'text': str}
    """
    if not text:
        return []
    if isinstance(text, (list, tuple)):
        raw_text = '\n\n'.join(str(x) for x in text if x)
    else:
        raw_text = str(text)

    raw_text = raw_text.replace('\r\n', '\n').replace('\r', '\n')
    lines = raw_text.split('\n')
    
    blocks = []
    current_para_lines = []
    
    def flush_para():
        if current_para_lines:
            joined = ' '.join(l.strip() for l in current_para_lines if l.strip())
            joined = re.sub(r'  +', ' ', joined).strip()
            if joined:
                blocks.append({'type': 'paragraph', 'text': joined})
            current_para_lines.clear()

    generic_header_re = re.compile(
        r'^#{1,6}\s*(?:بیانات استاد|تدریس استاد|تدریس کلاسی|بیانات کلاسی|متن پیاده\s*سازی|'
        r'پیاده\s*سازی صوت|قطعه\s*(?:\d+|اول|دوم|سوم|چهارم|پنجم|ششم|هفتم|هشتم|نهم|دهم)|'
        r'بخش\s*\d+|پارت\s*\d+|ترنسکریپت|جلسه\s*\d+|اسلاید\s*\d+)[\s:]*$', re.I
    )
    
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush_para()
            continue
            
        # 1. Filter out generic template headers
        if generic_header_re.match(line):
            flush_para()
            continue
            
        # 2. Check substantive markdown heading
        m_head = re.match(r'^(#{1,6})\s+(.+)$', line)
        if m_head:
            flush_para()
            h_level = len(m_head.group(1))
            h_text = m_head.group(2).strip()
            h_text = re.sub(r'[*#_]', '', h_text).strip()
            if h_text:
                blocks.append({'type': 'heading', 'level': h_level, 'text': h_text})
            continue
            
        # 3. Check bullet point
        m_bullet = re.match(r'^\s*[-*+•–—]\s+(.+)$', line)
        if m_bullet:
            flush_para()
            b_text = m_bullet.group(1).strip()
            lead = ''
            body = b_text
            m_lead = re.match(r'^\*\*(.*?)\*\*[:\s]*(.*)$', b_text)
            if m_lead:
                lead = m_lead.group(1).strip()
                if not lead.endswith(':'):
                    lead += ':'
                body = m_lead.group(2).strip()
            elif ':' in b_text and not b_text.startswith('http'):
                parts = b_text.split(':', 1)
                if len(parts[0].split()) <= 6:
                    lead = parts[0].strip() + ':'
                    body = parts[1].strip()
            blocks.append({'type': 'bullet', 'lead': lead, 'text': body})
            continue

        # 4. Check numbered list item
        m_num = re.match(r'^\s*([۰-۹0-9]+)[\.\)]\s+(.+)$', line)
        if m_num:
            flush_para()
            num = m_num.group(1)
            n_text = m_num.group(2).strip()
            blocks.append({'type': 'numbered', 'num': num, 'text': n_text})
            continue
            
        # 5. Continuous prose line
        current_para_lines.append(line)
        
    flush_para()
    return blocks


# -----------------------------------------------------------------------------
# Reference Note (ref_note) Sanitization & Duplicate Prefix Stripping
# -----------------------------------------------------------------------------

REF_NOTE_PREFIX_PATTERN = re.compile(
    r'^\s*(?:[💡📌ℹ️📖]+\s*)?'
    r'(?:'
        r'(?:شرح|نکات?|توضیحات?)\s+تکمیلی(?:\s+(?:رفرنس|مرجع))?'
        r'|'
        r'(?:شرح|نکات?|توضیحات?)\s+(?:رفرنس|مرجع)'
        r'|'
        r'(?:رفرنس|مرجع)(?=\s*[\(:：\-—])'
        r'|'
        r'(?:Reference|Ref|Textbook)\s*(?:Note|Commentary)?(?=\s*[\(:：\-—])'
    r')'
    r'(?:\s*\([^)]*\))?'
    r'(?:\s*جهت\s+(?:تفهیم\s+مبحث|درک\s+بهتر|توضیح\s+بیشتر))?'
    r'\s*[:：\-—]?\s*',
    re.IGNORECASE
)


def has_ref_note_prefix(text: str) -> bool:
    """
    Checks if the given reference note starts with a redundant lead title,
    emoji, or textbook header (e.g., '💡 شرح تکمیلی رفرنس (هاریسون):').
    """
    if not text or not isinstance(text, str):
        return False
    stripped = text.strip()
    return bool(REF_NOTE_PREFIX_PATTERN.match(stripped) or re.match(r'^[💡📌ℹ️📖]+\s*', stripped))


def sanitize_ref_note(text: str) -> str:
    """
    Strips redundant lead titles, book citations, and emojis from reference notes,
    and sanitizes LaTeX math notation into Unicode.
    Ensures that ref_note contains pure substantive scientific commentary so that
    Word rendering does not result in duplicate titles (Dual Prepending).
    Handles repeated prefix injections and leading emojis safely.
    """
    if not text or not isinstance(text, str):
        return ""
    cleaned = sanitize_latex_math(text.strip())
    while True:
        m = REF_NOTE_PREFIX_PATTERN.match(cleaned)
        if m and m.end() > 0:
            cleaned = cleaned[m.end():].strip()
        else:
            break
    cleaned = re.sub(r'^[💡📌ℹ️📖]+\s*', '', cleaned).strip()
    return cleaned



def clean_pamphlet_voice(text: str) -> str:
    """
    Direct Pamphlet Voice Transformer (v5.11.0):
    Eliminates colloquial third-person reporting phrases ('استاد گفتند', 'استاد در تبیین...',
    'استاد اشاره می‌کنند که', 'بر اساس فرمایش استاد') and converts them into direct,
    authoritative academic pamphlet voice with bold clinical leads (**موضوع:**).
    Ensures that the professor's spoken lecture is rendered in direct educational voice
    beneath the emerald header '🎙️ توضیحات و نکات بالینی استاد: [⏱️XX:YY]'.
    """
    if not text or not isinstance(text, str):
        return ""
    cleaned = text

    # 0. Strip LLM-injected redundant lecture headers or timestamp badges
    cleaned = re.sub(r'(?m)^\s*(?:🎙️\s*توضیحات و نکات بالینی.*?|🎙️\s*توضیحات.*?|\[(?:💡|⏱️)\s*[\d:]+\]\.?)\s*$', '', cleaned)
    cleaned = re.sub(r'\[(?:💡|⏱️)\s*[\d:]+\]\.?', '', cleaned)
    cleaned = re.sub(r'(?m)^\s*🎙️[^\n]*$', '', cleaned)

    # 1. Transform: استاد در تبیین/توضیح/بررسی X اشاره می‌کنند/توضیح می‌دهند که Y -> **X:** Y
    topic_pattern = re.compile(
        r'(?:^|\n|\.\s*)\s*استاد\s+(?:محترم\s+)?در\s+(?:تبیین|توضیح|بررسی)\s+([^:،\n]+?)\s+'
        r'(?:اشاره\s+(?:می‌کنند|کردند|نمودند)\s+که|توضیح\s+(?:می‌دهند|دادند)\s+که|تأکید\s+(?:می‌کنند|کردند)\s+که|بیان\s+(?:می‌کنند|کردند|فرمودند)\s+که|فرمودند\s+که|گفتند\s+که)\s*',
        re.MULTILINE
    )
    cleaned = topic_pattern.sub(lambda m: f'\n\n**{m.group(1).strip()}:** ', cleaned)

    # 2. Strip lead-in reporting phrases: استاد اشاره می‌کنند که / استاد توضیح دادند که / استاد فرمودند که
    lead_pattern = re.compile(
        r'(?:^|\n|\.\s*)\s*استاد\s+(?:محترم\s+)?(?:در\s+این\s+بخش\s+|در\s+ادامه\s+)?'
        r'(?:اشاره\s+(?:می‌کنند|کردند|نمودند)\s+که|توضیح\s+(?:می‌دهند|دادند)\s+که|تأکید\s+(?:می‌کنند|کردند)\s+که|بیان\s+(?:می‌کنند|کردند|فرمودند)\s+که|فرمودند\s+که|گفتند\s+که|مطرح\s+(?:کردند|می‌کنند)\s+که|عنوان\s+(?:کردند|می‌کنند)\s+که|یادآور\s+شدند\s+که|خاطرنشان\s+کردند\s+که)\s*',
        re.MULTILINE
    )
    cleaned = lead_pattern.sub(lambda m: '\n\n' if '\n' in m.group(0) else '. ', cleaned)

    # 3. Strip: بر اساس / طبق / مطابق توضیحات استاد
    base_pattern = re.compile(
        r'(?:بر\s+اساس|طبق|مطابق)\s+(?:توضیحات|فرموده|فرمایش|بیانات|گفته‌های|نکات|آموزش‌های)\s+استاد[،:]?\s*',
        re.IGNORECASE
    )
    cleaned = base_pattern.sub('', cleaned)

    # 4. Strip: همان‌طور که استاد فرمودند/گفتند
    as_said_pattern = re.compile(
        r'(?:همان‌طور|همانگونه)\s+که\s+استاد\s+(?:فرمودند|گفتند|توضیح\s+دادند|اشاره\s+کردند)[،:]?\s*',
        re.IGNORECASE
    )
    cleaned = as_said_pattern.sub('', cleaned)

    # 5. Strip trailing: به گفته استاد / طبق نظر استاد
    trail_pattern = re.compile(
        r'[،,]?\s*(?:به\s+گفته|طبق\s+نظر|بر\s+اساس\s+گفته|از\s+نظر)\s+استاد(?=[\.\n،]|$)',
        re.IGNORECASE
    )
    cleaned = trail_pattern.sub('', cleaned)

    # 6. Clean consecutive newlines/spaces
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    cleaned = re.sub(r'^\s*[\.،]\s*', '', cleaned)
    return cleaned.strip()


CLINICAL_NEGATION_AND_CAVEAT_MARKERS = {
    "نباید", "ممنوع", "کنترااندیکه", "کنترااندیکاسیون", "منع مصرف", "مطلقا", "مطلقاً",
    "برخلاف", "برعکس", "استثنا", "استثناء", "به‌جز", "به جز", "مگر", "حتماً", "حتما",
    "الزاماً", "الزاما", "اورژانس", "اورژانسی", "کشنده", "خطرناک", "تله", "امتحانی",
    "اشتباه", "نادرست", "نیست", "نمی‌شود", "نمی‌گردد", "ندارد", "ندارند", "ناشتا",
    "قبل از غذا", "بعد از غذا", "معده خالی", "الزامی", "ضروری", "بارداری", "حاملگی", "شیردهی", "کودکان", "سالمندان",
    "contraindicated", "never", "avoid", "except", "unless", "fatal", "emergency", "caveat",
}

_NORMALIZED_CAVEAT_MARKERS = {normalize_for_matching(m) for m in CLINICAL_NEGATION_AND_CAVEAT_MARKERS}


def _has_clinical_negation_or_caveat(text: str, slide_text_norm: str = "") -> bool:
    """Return True if text contains a clinical negation/caveat marker not already in slide_text_norm."""
    if not text:
        return False
    norm_t = normalize_for_matching(text)
    t_tokens = set(norm_t.split())
    sl_tokens = set(slide_text_norm.split()) if slide_text_norm else set()
    for marker in _NORMALIZED_CAVEAT_MARKERS:
        if not marker:
            continue
        if " " in marker:
            if marker in norm_t and marker not in slide_text_norm:
                return True
        else:
            if marker in t_tokens and marker not in sl_tokens:
                return True
    return False


def _extract_table_texts(td: Any) -> List[str]:
    """Extract cell/header strings from table_data in either dict or 2D list format."""
    texts: List[str] = []
    if not td:
        return texts
    if isinstance(td, dict):
        for h in td.get("headers", []) or []:
            if h is not None:
                texts.append(str(h))
        rows = td.get("rows") or td.get("items") or []
        for r in rows:
            if isinstance(r, dict):
                for key in ("cols", "cells"):
                    for c in r.get(key, []) or []:
                        if c is not None:
                            texts.append(str(c))
                if r.get("text"):
                    texts.append(str(r["text"]))
                if not any(k in r for k in ("cols", "cells", "text")):
                    for v in r.values():
                        if v is not None:
                            texts.append(str(v))
            elif isinstance(r, (list, tuple)):
                for c in r:
                    if c is not None:
                        texts.append(str(c))
            elif r is not None:
                texts.append(str(r))
    elif isinstance(td, (list, tuple)):
        for t_row in td:
            if isinstance(t_row, (list, tuple)):
                texts.extend(str(c) for c in t_row if c is not None)
            elif isinstance(t_row, dict):
                texts.extend(_extract_table_texts(t_row))
            elif t_row is not None:
                texts.append(str(t_row))
    return texts


def detect_lecture_termination_slide(slides_sorted: list) -> Optional[int]:
    """
    Detect the slide number where the professor actually ended the lecture.
    - Definitive phrases ('آخرین اسلاید', 'پایان جلسه', 'اتمام درس', 'خداحافظ', etc.) count at any slide
      unless a later slide has an advancing audio timestamp.
    - Position-dependent greetings ('خسته نباشید', 'موفق باشید') only count in the second half of the deck
      (s_num >= max(3, int(total_slides * 0.50))) when no later slide has an advancing audio timestamp.
    Returns the LAST valid termination slide_number, or None.
    """
    if not slides_sorted:
        return None
    total_slides = len(slides_sorted)
    definitive_phrases = [
        "آخرین اسلاید", "آخرین اسلایدم", "پایان جلسه", "اتمام درس", "اتمام این جلسه", "خداحافظ"
    ]
    position_dependent_phrases = ["خسته نباشید", "موفق باشید"]

    def _slide_times(s_obj: dict) -> tuple[Optional[int], Optional[int]]:
        rng = (s_obj.get("audio_time_range") or "").strip()
        if not rng or s_obj.get("is_skipped") or s_obj.get("unvoiced"):
            return None, None
        m = re.findall(r'(\d{1,2}:\d{2}(?::\d{2})?)', rng)
        if not m:
            return None, None
        st = parse_time_to_seconds(m[0])
        en = parse_time_to_seconds(m[-1]) if len(m) > 1 else st
        return st, en

    times_list = [_slide_times(s) for s in slides_sorted]
    last_valid_term: Optional[int] = None

    for idx, s_obj in enumerate(slides_sorted):
        if not isinstance(s_obj, dict):
            continue
        s_num = int(s_obj.get("slide_number", 0) or 0)
        spk = s_obj.get("spoken_lecture", "") or ""
        has_def = any(tp in spk for tp in definitive_phrases)
        has_pos = any(tp in spk for tp in position_dependent_phrases)
        if not has_def and not has_pos:
            continue
        if not has_def and s_num < max(3, int(total_slides * 0.50)):
            continue

        cur_st, cur_en = times_list[idx]
        cur_ref = cur_en if cur_en is not None else (cur_st if cur_st is not None else 0)
        has_subsequent_advancing_audio = False
        for j in range(idx + 1, total_slides):
            nxt_st, nxt_en = times_list[j]
            if nxt_st is not None and nxt_st > cur_ref:
                has_subsequent_advancing_audio = True
                break
        if not has_subsequent_advancing_audio:
            last_valid_term = s_num

    return last_valid_term


def prune_redundant_slide_reading(slide_obj: dict, raw_slide: Optional[dict] = None) -> str:
    """
    Subtractive Spoken Lecture Deduplication Engine:
    Compares the professor's spoken lecture (Track 1) against the slide content (Track 2 bullets,
    tables, title, and raw slide).
    
    Removes sentences or lines that merely read aloud or repeat what is already stated in the slide,
    while strictly preserving:
    - Unique pathophysiological reasoning, clinical anecdotes, and oral elaborations
    - Structured lead-ins, subheadings, and clinical alert signs (e.g. '۱. ...:', '🚨 نکته بالینی:')
    - Clinical pearls, diagnostic caveats, drug dosages, and novel numbers
    
    If 100% of the speech on a slide was redundant slide-reading (zero unique commentary),
    returns "" (empty string) to trigger Silent Suppression in Word rendering.
    """
    if not isinstance(slide_obj, dict):
        return ""
    spoken = slide_obj.get("spoken_lecture", "")
    if not spoken or not str(spoken).strip():
        return ""

    # Always ensure direct pamphlet voice
    spoken = clean_pamphlet_voice(spoken)
    if not spoken.strip():
        return ""

    # Visual Slide Protocol: Schematic, cartoon, or diagram series slides with 0 text bullets
    # must NOT have their spoken mechanisms or explanations suppressed!
    raw = raw_slide or slide_obj.get("raw_slide")
    is_visual_slide = bool(
        slide_obj.get("is_visual")
        or (raw and raw.get("is_visual"))
        or slide_obj.get("has_diagram")
        or slide_obj.get("fig_paths")
        or (not slide_obj.get("bullets") and not (raw and raw.get("bullets")))
    )
    if is_visual_slide and not slide_obj.get("bullets"):
        return spoken

    slide_bullets = []
    for b in slide_obj.get("bullets", []):
        if isinstance(b, dict):
            slide_bullets.append((b.get("lead", ""), b.get("text") or b.get("body") or ""))
        elif isinstance(b, str):
            b_lead, b_text = split_structured_lead(b)
            slide_bullets.append((b_lead, b_text))

    raw = raw_slide or slide_obj.get("raw_slide")
    if isinstance(raw, dict):
        for b in raw.get("bullets", []):
            if isinstance(b, dict):
                slide_bullets.append((b.get("lead", ""), b.get("text") or b.get("body") or ""))
            elif isinstance(b, str):
                b_lead, b_text = split_structured_lead(b)
                slide_bullets.append((b_lead, b_text))

    slide_parts = [slide_obj.get("title", ""), slide_obj.get("title_fa", "")]
    for l, t in slide_bullets:
        slide_parts.append(f"{l} {t}")
    slide_parts.extend(_extract_table_texts(slide_obj.get("table_data")))

    if isinstance(raw, dict):
        slide_parts.append(raw.get("title", ""))
        slide_parts.extend(_extract_table_texts(raw.get("table_data")))
        for rt in raw.get("raw_tables", []) or []:
            slide_parts.extend(_extract_table_texts(rt))

    slide_text = " ".join(p for p in slide_parts if p)
    norm_slide_text = normalize_for_matching(slide_text)
    slide_substantive = extract_substantive_tokens(slide_text)
    slide_facts = extract_clinical_facts(slide_text)
    slide_numbers = set().union(
        slide_facts.get("numbers", set()),
        slide_facts.get("percentages", set()),
        slide_facts.get("dosages", set()),
        slide_facts.get("ranges", set()),
        slide_facts.get("lab_values", set()),
    )

    AUX_VERB_STEMS = {
        "یابد", "شود", "گردد", "دارد", "هستند", "باشند", "کنند", "کنیم", "دادند",
        "داد", "رسد", "دید", "رفت", "آمد", "می‌شود", "می‌گردد", "می‌یابد", "است",
        "بود", "می‌کند", "گفته", "پرداختند", "نمودند", "دارند", "باشیم", "باشید"
    }

    def is_token_covered(tok: str) -> bool:
        if tok in slide_substantive or tok.lower() in slide_substantive:
            return True
        t_stem = tok
        for sfx in ("ی", "ها", "های", "ان", "ات", "مند", "گون"):
            if t_stem.endswith(sfx) and len(t_stem) > len(sfx) + 2:
                t_stem = t_stem[:-len(sfx)]
                break
        if t_stem in slide_substantive:
            return True
        if evaluate_concept_overlap({tok}, slide_substantive, slide_text):
            return True
        for st in slide_substantive:
            st_stem = st
            for sfx in ("ی", "ها", "های", "ان", "ات"):
                if st_stem.endswith(sfx) and len(st_stem) > len(sfx) + 2:
                    st_stem = st_stem[:-len(sfx)]
                    break
            if t_stem == st_stem:
                return True
            # Allow minor Persian prefix/suffix inflection only for words >= 5 chars and length diff <= 2
            if (
                len(tok) >= 5
                and len(st) >= 5
                and abs(len(tok) - len(st)) <= 2
                and any("\u0600" <= c <= "\u06ff" for c in tok)
                and (tok.startswith(st) or st.startswith(tok))
            ):
                return True
        return False

    GENUINE_PEARL_MARKERS = (
        "🚨", "⚠️", "کیس بالینی", "هشدار اورژانس", "نکته امتحانی", "نکته بالینی",
        "نکته تشخیصی", "نکته کلیدی", "مکانیسم پاتوفیزیولوژی"
    )

    DIAGNOSTIC_OR_DRUG_PATTERNS = [
        r"\bMBS\b", r"\bPPI\b", r"\bEGD\b", r"\bCT\b", r"\bMRI\b", r"\bCXR\b",
        r"\bHBsAg\b", r"\bAnti-HBc\b", r"\bHBeAg\b", r"\bHBV\b", r"\bHCV\b",
        r"گراند گلاس", r"گراندگلاس", r"هپاتوسیت", r"سیتوپلاسم",
        r"ویدئوفلوروسکوپی", r"باریم", r"مانومتری", r"اندوسکوپی", r"آندوسکوپی",
        r"بیوپسی", r"سیتولوژی", r"سونوگرافی", r"دارو", r"دوز", r"میلی‌گرم", r"میلی گرم",
        r"جراحی", r"درمان خط", r"خط اول", r"پروتکل", r"الگوریتم", r"غربالگری", r"پروفیلاکسی"
    ]

    GENERIC_PARAPHRASE_TOKENS = {
        normalize_for_matching(w) for w in [
            "اطلاق", "می‌شود", "می‌گردد", "می‌یابد", "تظاهر", "پیدا", "می‌کند", "است",
            "مرحله", "فاز", "محدود", "منحصراً", "آغاز", "اداره", "انتقال", "شدید",
            "علت", "ناشی", "ریشه", "دنبال", "تجربه", "پیشین", "نظیر", "مهم", "شامل",
            "عبارتند", "عبارت", "مربوط", "داشته", "باشد", "باشند", "گردند", "شوند",
            "فراهم", "می‌سازد", "سازد", "مانع", "برگشت", "ورود", "جلوگیری", "امکان",
            "محتویات", "کاملاً", "بازتابی", "بخش", "قسمت", "عنوان", "تعریف",
            "حالت", "معمولا", "معمولاً", "ناتوان", "لقمه", "غذا", "کنترل", "عبور",
            "قوس", "قوس‌ها", "قوس‌های", "کامی", "قدامی", "محض", "فازها", "فازهای",
            "درگیر", "ویژگی", "بارز"
        ]
    }

    def has_novel_clinical_entity(text: str, sl_text: str) -> bool:
        norm_sl = normalize_for_matching(sl_text)
        norm_txt = normalize_for_matching(text)
        txt_tokens = set(norm_txt.split())
        sl_tokens = set(norm_sl.split())
        for pat in DIAGNOSTIC_OR_DRUG_PATTERNS:
            match = re.search(pat, text, re.IGNORECASE)
            if match:
                matched_term = normalize_for_matching(match.group(0))
                if matched_term not in norm_sl:
                    return True
        for drug in PERSIAN_PHARMA_INTERVENTIONS:
            if not drug or len(drug) < 3:
                continue
            if " " in drug:
                if drug in norm_txt and drug not in norm_sl:
                    return True
            else:
                if drug in txt_tokens and drug not in sl_tokens:
                    return True
        for term in UNIFIED_SPECIFIC_MEDICAL_TERMS.keys():
            norm_term = normalize_for_matching(term)
            if not norm_term or len(norm_term) < 3:
                continue
            if " " in norm_term:
                if norm_term in norm_txt and norm_term not in norm_sl:
                    return True
            else:
                if norm_term in txt_tokens and norm_term not in sl_tokens:
                    return True
        return False

    def clean_lead_anchor(lead_str: str) -> str:
        cleaned = re.sub(r"^[۰-۹0-9\.\-\s•\*\#\(\)]+", "", lead_str or "")
        cleaned = re.sub(r"[\:\：\-\–\—\(\)]+$", "", cleaned)
        return normalize_for_matching(cleaned).strip()

    # 1. Whole-slide paraphrase check (Silent Suppression)
    if slide_bullets:
        has_pearl = any(m in spoken for m in GENUINE_PEARL_MARKERS)
        sp_facts = extract_clinical_facts(spoken)
        sp_numbers = set().union(
            sp_facts.get("numbers", set()),
            sp_facts.get("percentages", set()),
            sp_facts.get("dosages", set()),
            sp_facts.get("ranges", set()),
            sp_facts.get("lab_values", set()),
        )
        has_novel_fact = (
            bool(sp_numbers - slide_numbers)
            or has_novel_clinical_entity(spoken, slide_text)
            or _has_clinical_negation_or_caveat(spoken, norm_slide_text)
        )

        if not has_pearl and not has_novel_fact:
            bullet_concepts = []
            for b_lead, b_text in slide_bullets:
                toks = {normalize_for_matching(t) for t in extract_substantive_tokens(b_lead + " " + b_text)
                        if len(t) > 2 and t.lower() not in ("phase", "oral", "pharyngeal", "esophageal", "مرحله", "فاز", "مراحل")}
                if toks:
                    bullet_concepts.append(toks)

            spoken_norm = normalize_for_matching(spoken)
            covered_bullets = sum(1 for b_c in bullet_concepts if any(c in spoken_norm for c in b_c))
            if bullet_concepts and (covered_bullets == len(bullet_concepts) or (covered_bullets / len(bullet_concepts) >= 0.70)):
                sp_toks = {normalize_for_matching(t) for t in extract_substantive_tokens(spoken)}
                uncovered = {t for t in sp_toks if t not in GENERIC_PARAPHRASE_TOKENS and not is_token_covered(t)}
                if len(uncovered) <= 2:
                    return ""

    # 2. Block/line level pruning
    lines = [l.strip() for l in spoken.splitlines() if l.strip()]
    kept_lines = []

    for line in lines:
        has_marker = any(m in line for m in GENUINE_PEARL_MARKERS)
        ln_facts = extract_clinical_facts(line)
        ln_numbers = set().union(
            ln_facts.get("numbers", set()),
            ln_facts.get("percentages", set()),
            ln_facts.get("dosages", set()),
            ln_facts.get("ranges", set()),
            ln_facts.get("lab_values", set()),
        )
        novel_numbers = ln_numbers - slide_numbers
        has_entity = has_novel_clinical_entity(line, slide_text)

        lead, body = split_structured_lead(line)

        # If a lead matches a slide bullet lead, NEVER blindly drop the whole paragraph;
        # check body coverage + clinical caveat/negation/entity guards.
        if lead and not body.strip():
            continue

        GENERIC_SECTION_LEADS = {
            normalize_for_matching(g) for g in (
                "درمان", "درمان دارویی", "درمان جراحی", "تشخیص", "عوارض", "علائم",
                "پیش‌آگهی", "پیش آگهی", "اپیدمیولوژی", "علل", "اتیولوژی", "کلیات",
                "یافته", "یافته‌ها", "مدیریت", "ارزیابی", "اقدامات", "اندیکاسیون",
                "کنترااندیکاسیون", "نکته", "نکات", "مراقبت", "پیگیری",
            )
        }
        if lead and not has_marker and not novel_numbers and not has_entity and not _has_clinical_negation_or_caveat(line, norm_slide_text):
            norm_lead = clean_lead_anchor(lead)
            is_generic_lead = norm_lead in GENERIC_SECTION_LEADS
            matched_lead = False
            if not is_generic_lead:
                for b_lead, _ in slide_bullets:
                    norm_b_lead = clean_lead_anchor(b_lead)
                    if not norm_b_lead:
                        continue
                    lead_tokens = set(norm_lead.split())
                    b_lead_tokens = set(norm_b_lead.split())
                    common_lead = lead_tokens & b_lead_tokens
                    if norm_lead in norm_b_lead or norm_b_lead in norm_lead or (len(common_lead) >= 1 and any(len(t) > 2 for t in common_lead)):
                        matched_lead = True
                        break
            if matched_lead:
                body_toks = extract_substantive_tokens(body)
                if not body_toks:
                    continue
                body_covered = {t for t in body_toks if is_token_covered(t)}
                if len(body_covered) >= 1:
                    continue

        # Sentence-level check for lines (with or without leads)
        target_text = body if lead else line
        sentences = [s.strip() for s in re.split(r'(?<!\d)[.!?؛\?](?!\d)\s*', target_text) if s.strip()]
        if not sentences:
            sentences = [target_text]

        kept_sentences = []
        for sent in sentences:
            sent_toks = extract_substantive_tokens(sent)
            sent_facts = extract_clinical_facts(sent)
            sent_numbers = set().union(
                sent_facts.get("numbers", set()),
                sent_facts.get("percentages", set()),
                sent_facts.get("dosages", set()),
                sent_facts.get("ranges", set()),
                sent_facts.get("lab_values", set()),
            )
            s_novel_numbers = sent_numbers - slide_numbers
            s_has_entity = has_novel_clinical_entity(sent, slide_text)
            s_has_caveat = _has_clinical_negation_or_caveat(sent, norm_slide_text)

            if not has_marker and not s_novel_numbers and not s_has_entity and not s_has_caveat:
                covered_toks = {t for t in sent_toks if is_token_covered(t)}
                novel_toks = {t for t in (sent_toks - covered_toks) if normalize_for_matching(t) not in GENERIC_PARAPHRASE_TOKENS}
                cov_ratio = (len(covered_toks) / len(sent_toks)) if sent_toks else 0.0
                if len(sent_toks) >= 2 and cov_ratio >= 0.75 and len(novel_toks) == 0:
                    continue
                if len(sent_toks) >= 6 and cov_ratio >= 0.80 and len(novel_toks) <= 1:
                    continue

            kept_sentences.append(sent)

        if kept_sentences:
            if lead:
                reconstructed_body = ". ".join(kept_sentences)
                if not reconstructed_body.endswith((".", "!", "؟")):
                    reconstructed_body += "."
                kept_lines.append(f"{lead} {reconstructed_body}")
            else:
                if len(kept_sentences) == len(sentences):
                    kept_lines.append(line)
                else:
                    reconstructed = ". ".join(kept_sentences)
                    if not reconstructed.endswith((".", "!", "؟")):
                        reconstructed += "."
                    kept_lines.append(reconstructed)

    return "\n\n".join(kept_lines).strip()

