# translate-pdf-skill

A small Codex skill plus reusable script for translating a text-based PDF into Chinese and generating a new readable Chinese PDF.

## What is in this repo

- `SKILL.md`: the Codex skill definition
- `scripts/translate_pdf.py`: the reusable translation + PDF rebuild script
- `tests/test_translate_pdf.py`: minimal unit tests for block parsing and heading detection
- `references/terminology.md`: protected-term guidance
- `examples/founders-playbook/`: original English PDF and generated Chinese PDF

## What it does

The workflow is optimized for PDFs that already contain an extractable text layer.

It:

1. extracts text with `pypdf`
2. cleans line-break artifacts and basic layout noise
3. protects product names and acronyms from accidental translation
4. translates blocks with caching
5. rebuilds a readable output PDF with `reportlab`

This repo is not designed for pixel-perfect visual reproduction of the source layout.

## Best fit

Use this when:

- the source PDF is text-based, not image-only
- you want a Chinese PDF as output
- readability matters more than preserving the exact original page geometry

For scanned PDFs, add an OCR step first.

## Example command

Using the bundled Codex Python runtime:

```bash
'/Users/coderlim/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3' \
  scripts/translate_pdf.py \
  input.pdf \
  output-zh-CN.pdf
```

Optional flags:

```bash
--cache-file path/to/cache.json
--glossary-file path/to/glossary.json
--title "Custom Output Title"
--font-file /path/to/font.ttf
```

## Dependencies

The script expects:

- `pypdf`
- `reportlab`

It auto-installs `deep-translator` into a local `.vendor/` directory if needed.

## Example artifacts

See:

- `examples/founders-playbook/The-Founders-Playbook-en.pdf`
- `examples/founders-playbook/The-Founders-Playbook-zh-CN.pdf`

## Notes

- Translation quality is good enough for fast internal use, but terminology should still be spot-checked.
- Complex tables, multi-column layouts, and heavily designed pages may need manual cleanup after translation.
