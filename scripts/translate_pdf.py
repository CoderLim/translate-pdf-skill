from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer


DEFAULT_PROTECTED_TERMS = (
    "Claude Code",
    "Claude Cowork",
    "Claude",
    "ChatGPT",
    "OpenAI",
    "Slack",
    "LinkedIn",
    "CRM",
    "KPI",
    "PRD",
    "MVP",
    "TAM",
    "SAM",
    "SOM",
)

DEFAULT_ZH_GLOSSARY = {
    "Contents": "目录",
    "Resources": "资源",
    "Introduction": "引言",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Translate a text-based PDF into Chinese and rebuild it as a new PDF."
    )
    parser.add_argument("input_pdf", type=Path, help="Path to the source PDF.")
    parser.add_argument("output_pdf", type=Path, help="Path for the translated PDF.")
    parser.add_argument(
        "--target-lang",
        default="zh-CN",
        help="Target translation language for Google Translate. Default: zh-CN.",
    )
    parser.add_argument(
        "--cache-file",
        type=Path,
        help="Optional JSON cache file for translated blocks. Defaults to <output>.cache.json.",
    )
    parser.add_argument(
        "--title",
        help="Optional output PDF title. Defaults to '<input stem> (<target-lang>)'.",
    )
    parser.add_argument(
        "--glossary-file",
        type=Path,
        help="Optional JSON file with exact-match source-to-target overrides.",
    )
    parser.add_argument(
        "--font-file",
        type=Path,
        help="Optional TTF/OTF font file for non-Chinese targets or custom typography.",
    )
    return parser.parse_args()


def ensure_google_translator():
    try:
        from deep_translator import GoogleTranslator

        return GoogleTranslator
    except ImportError:
        vendor_dir = Path(__file__).resolve().parents[1] / ".vendor"
        vendor_dir.mkdir(parents=True, exist_ok=True)
        package_dir = vendor_dir / "deep_translator"
        if not package_dir.exists():
            subprocess.check_call(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--quiet",
                    "--target",
                    str(vendor_dir),
                    "deep-translator",
                ]
            )
        sys.path.insert(0, str(vendor_dir))
        from deep_translator import GoogleTranslator

        return GoogleTranslator


def load_cache(path: Path) -> dict[str, str]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_cache(path: Path, cache: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def load_glossary(path: Path | None, target_lang: str) -> dict[str, str]:
    glossary = dict(DEFAULT_ZH_GLOSSARY if target_lang.startswith("zh") else {})
    if path is None:
        return glossary
    loaded = json.loads(path.read_text(encoding="utf-8"))
    glossary.update(loaded)
    return glossary


def term_placeholder(index: int) -> str:
    return f"__TERM_{index}__"


def protect_terms(text: str, terms: tuple[str, ...]) -> str:
    protected = text
    for index, term in enumerate(sorted(terms, key=len, reverse=True)):
        protected = protected.replace(term, term_placeholder(index))
    return protected


def restore_terms(text: str, terms: tuple[str, ...]) -> str:
    restored = text
    for index, term in enumerate(sorted(terms, key=len, reverse=True)):
        restored = restored.replace(term_placeholder(index), term)
    return restored


def fix_extraction_artifacts(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\x00", "")
    text = re.sub(r"\b([A-Z])\s+([a-z])", r"\1\2", text)
    text = re.sub(r"\s+([,.;:?!])", r"\1", text)
    text = re.sub(r"([A-Za-z])\s+([’'])\s*([A-Za-z])", r"\1\2\3", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def is_page_number(line: str) -> bool:
    return bool(re.fullmatch(r"\d+", line.strip()))


def is_bullet(line: str) -> bool:
    return bool(re.match(r"^(•|-)\s+", line) or re.match(r"^\d+\.\s+", line))


def looks_like_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if re.fullmatch(r"Chapter \d+", stripped):
        return True
    if len(stripped) > 80 or stripped.endswith((".", "?", "!")):
        return False
    words = re.findall(r"[A-Za-z][A-Za-z’'-]*", stripped)
    if not words:
        return False
    titleish = sum(1 for word in words if word[0].isupper())
    return titleish >= max(1, len(words) // 2)


def split_toc_line(line: str) -> str:
    match = re.fullmatch(r"(.+?)\s+\d+", line.strip())
    return match.group(1) if match else line


def page_to_blocks(page_num: int, raw_text: str) -> list[dict[str, str]]:
    text = raw_text.replace("\x00", "")
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and (not lines[-1].strip() or is_page_number(lines[-1])):
        lines.pop()

    blocks: list[dict[str, str]] = []
    current: list[str] = []

    def flush_paragraph() -> None:
        if current:
            paragraph = fix_extraction_artifacts(" ".join(current))
            if paragraph:
                blocks.append({"type": "paragraph", "text": paragraph})
            current.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped or is_page_number(stripped):
            flush_paragraph()
            continue

        if page_num == 2 and stripped != "Contents":
            stripped = split_toc_line(stripped)

        if is_bullet(stripped):
            flush_paragraph()
            blocks.append({"type": "bullet", "text": fix_extraction_artifacts(stripped)})
            continue

        if looks_like_heading(stripped):
            flush_paragraph()
            blocks.append({"type": "heading", "text": fix_extraction_artifacts(stripped)})
            continue

        current.append(stripped)
        if stripped.endswith((".", "?", "!", ":")) and len(" ".join(current)) > 220:
            flush_paragraph()

    flush_paragraph()
    return blocks


def special_translation(text: str, glossary: dict[str, str], target_lang: str) -> str | None:
    if text in glossary:
        return glossary[text]

    chapter_match = re.fullmatch(r"Chapter (\d+)", text)
    if chapter_match and target_lang.startswith("zh"):
        return f"第 {chapter_match.group(1)} 章"

    return None


def translate_text(
    text: str,
    translator: Any,
    cache: dict[str, str],
    cache_path: Path,
    glossary: dict[str, str],
    protected_terms: tuple[str, ...],
    target_lang: str,
) -> str:
    manual = special_translation(text, glossary, target_lang)
    if manual is not None:
        return manual

    if text in cache:
        return cache[text]

    source = protect_terms(text, protected_terms)
    last_error: Exception | None = None
    for attempt in range(5):
        try:
            translated = translator.translate(source)
            translated = restore_terms(translated, protected_terms)
            translated = translated.replace("AI-native", "AI 原生")
            translated = translated.replace("AI Native", "AI 原生")
            translated = re.sub(r"\s+", " ", translated).strip()
            cache[text] = translated
            if len(cache) % 25 == 0:
                save_cache(cache_path, cache)
            time.sleep(0.2)
            return translated
        except Exception as exc:  # pragma: no cover
            last_error = exc
            time.sleep(1.5 * (attempt + 1))

    raise RuntimeError(f"Failed to translate block: {text[:120]!r}") from last_error


def is_chapter_title_page(blocks: list[dict[str, str]]) -> bool:
    if len(blocks) < 2 or len(blocks) > 3:
        return False
    return blocks[0]["text"].startswith("Chapter ") and all(
        block["type"] == "heading" for block in blocks[:2]
    )


def is_cover_page(blocks: list[dict[str, str]]) -> bool:
    joined = " ".join(block["text"] for block in blocks)
    return "Founder’s Playbook" in joined or "Founder's Playbook" in joined


def drop_repeated_chapter_header(
    blocks: list[dict[str, str]],
    last_chapter: tuple[str, str] | None,
) -> list[dict[str, str]]:
    if not last_chapter or len(blocks) < 2:
        return blocks
    first, second = blocks[0]["text"], blocks[1]["text"]
    return blocks[2:] if (first, second) == last_chapter else blocks


def register_font(target_lang: str, font_file: Path | None) -> str:
    if font_file is not None:
        font_name = "CustomFont"
        pdfmetrics.registerFont(TTFont(font_name, str(font_file)))
        return font_name
    if target_lang.startswith("zh"):
        font_name = "STSong-Light"
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))
        return font_name
    return "Helvetica"


def make_styles(font_name: str) -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "TranslatedTitle",
            parent=base["Title"],
            fontName=font_name,
            fontSize=24,
            leading=30,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111111"),
            spaceAfter=18,
        ),
        "subtitle": ParagraphStyle(
            "TranslatedSubtitle",
            parent=base["Normal"],
            fontName=font_name,
            fontSize=11,
            leading=16,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#555555"),
            spaceAfter=12,
        ),
        "chapter": ParagraphStyle(
            "TranslatedChapter",
            parent=base["Heading1"],
            fontName=font_name,
            fontSize=20,
            leading=28,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111111"),
            spaceAfter=10,
            spaceBefore=18,
        ),
        "heading": ParagraphStyle(
            "TranslatedHeading",
            parent=base["Heading2"],
            fontName=font_name,
            fontSize=14,
            leading=20,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#111111"),
            spaceBefore=12,
            spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "TranslatedBody",
            parent=base["BodyText"],
            fontName=font_name,
            fontSize=11,
            leading=18,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#222222"),
            spaceAfter=8,
        ),
        "bullet": ParagraphStyle(
            "TranslatedBullet",
            parent=base["BodyText"],
            fontName=font_name,
            fontSize=11,
            leading=18,
            leftIndent=16,
            firstLineIndent=-10,
            bulletIndent=0,
            spaceAfter=6,
        ),
    }


def footer(canvas, doc) -> None:  # pragma: no cover
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#777777"))
    canvas.drawCentredString(A4[0] / 2, 18, str(doc.page))
    canvas.restoreState()


def safe_paragraph_text(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_story(
    pages: list[list[dict[str, str]]],
    translator: Any,
    cache: dict[str, str],
    cache_path: Path,
    glossary: dict[str, str],
    styles: dict[str, ParagraphStyle],
    protected_terms: tuple[str, ...],
    target_lang: str,
) -> list[Any]:
    story: list[Any] = []
    last_chapter: tuple[str, str] | None = None

    for index, blocks in enumerate(pages, start=1):
        if not blocks:
            continue

        if is_cover_page(blocks):
            cover_text = " ".join(block["text"] for block in blocks)
            story.append(Spacer(1, 150))
            story.append(
                Paragraph(
                    safe_paragraph_text(
                        translate_text(
                            cover_text,
                            translator,
                            cache,
                            cache_path,
                            glossary,
                            protected_terms,
                            target_lang,
                        )
                    ),
                    styles["title"],
                )
            )
            cover_note = (
                "This PDF was machine translated and reformatted for readability."
                if not target_lang.startswith("zh")
                else "本 PDF 基于原文文本层自动翻译，并为中文阅读重新排版。"
            )
            story.append(Paragraph(safe_paragraph_text(cover_note), styles["subtitle"]))
            story.append(PageBreak())
            continue

        if is_chapter_title_page(blocks):
            chapter = translate_text(
                blocks[0]["text"],
                translator,
                cache,
                cache_path,
                glossary,
                protected_terms,
                target_lang,
            )
            title = translate_text(
                blocks[1]["text"],
                translator,
                cache,
                cache_path,
                glossary,
                protected_terms,
                target_lang,
            )
            story.append(Spacer(1, 120))
            story.append(Paragraph(safe_paragraph_text(chapter), styles["chapter"]))
            story.append(Spacer(1, 8))
            story.append(Paragraph(safe_paragraph_text(title), styles["title"]))
            story.append(PageBreak())
            last_chapter = (blocks[0]["text"], blocks[1]["text"])
            continue

        blocks = drop_repeated_chapter_header(blocks, last_chapter)
        if not blocks:
            continue

        for block in blocks:
            translated = translate_text(
                block["text"],
                translator,
                cache,
                cache_path,
                glossary,
                protected_terms,
                target_lang,
            )
            content = safe_paragraph_text(translated)
            style_name = "body"
            if block["type"] == "heading":
                style_name = "heading"
            elif block["type"] == "bullet":
                style_name = "bullet"
                if content.startswith(("• ", "- ")):
                    content = content[2:].strip()
                elif re.match(r"^\d+\.\s+", content):
                    content = re.sub(r"^\d+\.\s+", "", content)
                content = f"• {content}"
            story.append(Paragraph(content, styles[style_name]))

        if index == 2:
            story.append(PageBreak())

    return story


def translate_pdf(
    input_pdf: Path,
    output_pdf: Path,
    target_lang: str,
    cache_file: Path,
    title: str,
    glossary_file: Path | None,
    font_file: Path | None,
) -> None:
    if not input_pdf.exists():
        raise FileNotFoundError(f"Input PDF not found: {input_pdf}")

    GoogleTranslator = ensure_google_translator()
    translator = GoogleTranslator(source="auto", target=target_lang)
    glossary = load_glossary(glossary_file, target_lang)
    cache = load_cache(cache_file)

    reader = PdfReader(str(input_pdf))
    pages = [page_to_blocks(page_num, page.extract_text() or "") for page_num, page in enumerate(reader.pages, start=1)]
    if not any(pages):
        raise RuntimeError(
            "No text could be extracted from the PDF. This script expects a text-based PDF rather than a scanned document."
        )

    font_name = register_font(target_lang, font_file)
    styles = make_styles(font_name)
    story = build_story(
        pages,
        translator,
        cache,
        cache_file,
        glossary,
        styles,
        DEFAULT_PROTECTED_TERMS,
        target_lang,
    )
    save_cache(cache_file, cache)

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_pdf),
        pagesize=A4,
        leftMargin=46,
        rightMargin=46,
        topMargin=50,
        bottomMargin=34,
        title=title,
        author="Codex",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)


def main() -> int:
    args = parse_args()
    cache_file = args.cache_file or args.output_pdf.with_suffix(".cache.json")
    title = args.title or f"{args.input_pdf.stem} ({args.target_lang})"
    translate_pdf(
        input_pdf=args.input_pdf,
        output_pdf=args.output_pdf,
        target_lang=args.target_lang,
        cache_file=cache_file,
        title=title,
        glossary_file=args.glossary_file,
        font_file=args.font_file,
    )
    print(f"Wrote {args.output_pdf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
