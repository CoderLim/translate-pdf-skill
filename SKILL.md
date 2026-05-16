---
name: translate-pdf-zh
description: Use when translating a text-based PDF into Chinese and returning a new Chinese PDF with readable reflowed layout, cached block translations, and protected product terms
---

# Translate PDF to Chinese

Use this skill when the user wants an English or mixed-language PDF translated into Chinese and delivered as a new PDF.

## When to Use

- The source PDF has an extractable text layer.
- The user wants a readable Chinese PDF, not pixel-perfect visual reproduction.
- The document is long enough that caching, term protection, and batch translation matter.

Do not use this script-first path for scanned PDFs with no text layer. If text extraction fails, switch to OCR.

## Workflow

1. Verify the PDF is text-based by sampling `pypdf` extraction.
2. Run [`scripts/translate_pdf.py`](scripts/translate_pdf.py) to extract, clean, translate, and rebuild the PDF.
3. Preserve product names and acronyms with the built-in protected-term list.
4. Reuse a cache file on retries instead of retranslating the full document.
5. Spot-check a few pages for terminology drift, tables, and multi-column layout damage.

## Commands

Use the bundled Codex Python runtime when available because it already includes `pypdf` and `reportlab`.

```bash
'/Users/coderlim/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3' \
  scripts/translate_pdf.py \
  input.pdf \
  output-zh-CN.pdf
```

Optional flags:

- `--cache-file path/to/cache.json`
- `--glossary-file path/to/glossary.json`
- `--title "Custom Output Title"`
- `--font-file /path/to/font.ttf`

The script bootstraps `deep-translator` into a local `.vendor/` directory if it is missing.

## Output Expectations

- Keep headings, bullets, and chapter separator pages when they are detectable from the text layer.
- Reflow the content for Chinese readability instead of forcing the original page geometry.
- Keep examples and brand terms intact when possible.

## Example

See [`examples/founders-playbook`](examples/founders-playbook) for the original English PDF and a generated Chinese PDF produced with this workflow.
