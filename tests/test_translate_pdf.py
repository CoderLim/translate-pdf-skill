from pathlib import Path
import importlib.util
import unittest


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "translate_pdf.py"
SPEC = importlib.util.spec_from_file_location("translate_pdf", MODULE_PATH)
translate_pdf = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(translate_pdf)


class TranslatePdfTests(unittest.TestCase):
    def test_protect_terms_roundtrip(self) -> None:
        original = "Claude Code can update the CRM and summarize Slack threads."
        protected = translate_pdf.protect_terms(original, translate_pdf.DEFAULT_PROTECTED_TERMS)
        restored = translate_pdf.restore_terms(protected, translate_pdf.DEFAULT_PROTECTED_TERMS)
        self.assertEqual(restored, original)
        self.assertIn("__TERM_", protected)

    def test_toc_line_splits_trailing_page_number(self) -> None:
        self.assertEqual(
            translate_pdf.split_toc_line("Idea Stage 8"),
            "Idea Stage",
        )

    def test_page_to_blocks_classifies_headings_bullets_and_body(self) -> None:
        raw_text = "\n".join(
            [
                "Chapter 3",
                "Idea Stage",
                "",
                "Every startup founder starts from the same place:",
                "a problem they can't stop thinking about.",
                "",
                "• Is this problem real?",
                "9",
            ]
        )
        blocks = translate_pdf.page_to_blocks(9, raw_text)
        self.assertEqual(
            blocks,
            [
                {"type": "heading", "text": "Chapter 3"},
                {"type": "heading", "text": "Idea Stage"},
                {
                    "type": "paragraph",
                    "text": "Every startup founder starts from the same place: a problem they can't stop thinking about.",
                },
                {"type": "bullet", "text": "• Is this problem real?"},
            ],
        )

    def test_drop_repeated_chapter_header_removes_duplicate_running_header(self) -> None:
        blocks = [
            {"type": "heading", "text": "Chapter 3"},
            {"type": "heading", "text": "Idea Stage"},
            {"type": "paragraph", "text": "Body copy."},
        ]
        trimmed = translate_pdf.drop_repeated_chapter_header(blocks, ("Chapter 3", "Idea Stage"))
        self.assertEqual(trimmed, [{"type": "paragraph", "text": "Body copy."}])

    def test_chapter_title_page_requires_heading_pair(self) -> None:
        blocks = [
            {"type": "heading", "text": "Chapter 1"},
            {"type": "heading", "text": "The startup lifecycle, rebooted for 2026"},
        ]
        self.assertTrue(translate_pdf.is_chapter_title_page(blocks))


if __name__ == "__main__":
    unittest.main()
