# Page Audit
### Check a PDF-to-Docling handoff before indexing it.

A small local command-line audit of an **existing full-document Docling JSON export versus the original PDF**. It does not run OCR, rerun Docling, change the PDF, use a model, or upload documents. It makes missing page records, missing text and blank-looking pages visible in a machine-readable report.

## Quick start

Requires Python 3.11+ and Poppler tools (`pdfinfo`, `pdftotext`, `pdftoppm`) on PATH. Those tools are free; no Python packages are needed to audit. On macOS, Poppler is available via Homebrew (`brew install poppler`); on Debian/Ubuntu, `poppler-utils`. Install only if needed.

Export JSON from your normal Docling pipeline (for example, `result.document.save_as_json("document.json")` using a successful conversion). Keep the original corresponding PDF. Use the actual DoclingDocument object, not a server response wrapper or Markdown:

```sh
python3 page_audit.py original.pdf document.json > audit.json
```

If you have independently checked that page 4 is intentionally blank, explicitly allow it:

```sh
python3 page_audit.py original.pdf document.json --allow-blank 4 > audit.json
```

Exit 0 = no coverage red flags under these tests, **not** proven complete/correct.
Exit 1 = review one or more flags; JSON report still emitted.
Exit 2 = invalid/unreadable inputs or dependency failure; no report. Never interpret an empty report as success.

Run a self-contained example from this folder:

```sh
python3 page_audit.py examples/synthetic.pdf examples/loss.json --allow-blank 4
python3 -m unittest -v test_page_audit.py
```

The first command intentionally exits 1, naming pages 2 and 3. The original synthetic five-page PDF and prebuilt synthetic JSON examples are included. Regenerating them is optional and requires ReportLab and Pillow (`python3 generate_examples.py`).

## What it checks
- Independent page count with pdfinfo; one-based Docling page records must match the PDF.
- Body-reachable text and ordinary table-cell text using Docling page provenance, not every unlinked text object. Furniture is not counted as body text. Ambiguous multipage items and text without provenance are surfaced.
- Missing source-native text, and a rough native-token overlap heuristic (default 50%, applied only with at least five native tokens; adjustable via `--min-token-coverage`).
- When neither native nor output text is present, a low-resolution grayscale rendering distinguishes visible marks from an apparently white page. It is **not OCR**. Images, diagrams, or faint content may require visual review. A blank-looking page needs explicit acceptance, and an exemption cannot suppress visible-mark or native-text warnings.
- SHA-256 of both input files for recording what was audited (not proof they correspond).

Output contains page numbers, counts, flags, and input hashes, not the actual page text. It is useful as a review gate before RAG ingestion or AI-assisted reading. It intentionally does not certify semantic accuracy, word order, table correctness, figures, OCR quality, or the subsequent Markdown/chunk/index output; a mismatched JSON can pass by coincidence. Verify the source/export pair yourself. The JSON adapter is for whole-PDF, one-based DoclingDocument exports. Rich table cells, forms, headers, formulas, complex partitioned documents and picture traversal may need separate checks. Tokenization can be misleading for some languages (including unsegmented CJK), punctuation, ligatures and normalization. A flagged page is a request to review, not a conclusion of data loss. A white thumbnail does not prove a page is blank, and nonwhite pixels do not prove readable text exists.

## Why another tool? Demand and differentiation

Audience: people already using Docling to ingest PDF collections, who need to independently audit the JSON they will use downstream. Not a replacement PDF converter.

- [Docling #6221](https://github.com/docling-project/docling/issues/6221): a reported OCR failure leaves a page empty while the conversion status is SUCCESS. A separate commenter described repeated RAG ingestion problems and a per-page character-count workaround.
- [Docling #3473](https://github.com/docling-project/docling/issues/3473): a separate report describes OCR items not linked from the document body, resulting in lost Markdown content.
- [Docling #3839](https://github.com/docling-project/docling/issues/3839): independent report of recognized text disappearing after processing a rotated image; it is an adjacent failure class, not a tested PDF repro. Upstream fixes may supersede specific reports.

Docling's [native document model](https://docling-project.github.io/docling/reference/docling_document/) already records pages and provenance. Its conversion status/error/quality signals should be used, but page placeholders and unlinked items are possible; those fields do not independently compare to the source. [pdf-slice](https://github.com/kamalmosadegh/pdf-slice) already reports per-page provenance and warnings while extracting anew, and is preferable when the user wants another full conversion or OCR fallback. Page Audit instead accepts the *existing* Docling JSON and original PDF without new OCR or a second layout-model conversion. A simple native Poppler check is useful but cannot inspect the export graph or flag a visible image-only page lacking output. The narrow independent check is the difference. No user adoption or production benefit is established.

## Original synthetic comparison (not a live Docling run)

The same five-page generated PDF contains complete native text (1), longer native paragraph (2), raster text (3), blank page (4), and text-bearing table (5). Three Docling-shaped JSON fixture exports are derived from the same intended content. They are **manually generated test inputs**, not actual output captured from Docling. Page 2 in the loss variant keeps only two words; page 3 has an unlinked text object, while the page map still has all five entries. The missing variant also deletes page 3's page record. The control has all text and explicit approval of page 4 as blank.

| Fixture | Simulated successful status + expected page count | This audit |
|---|---|---|
| Complete | Accept | No red flags, exit 0 |
| Loss, placeholders present | Accept (5/5 page records) | Review pages 2 and 3, exit 1 |
| Missing page | Review (4/5) but no check of page 2 | Review pages 2 and 3, exit 1 |

On this fixture the independent audit flags both known losses with the page map intact; status/page-count alone flags neither. A native-text-only comparison can identify page 2, but page 3 has no native text in either the real source PDF or the simulated lost export; rendering and graph inspection surface that case. Page 4 is not erroneously flagged when explicitly marked blank. See the included `*-report.json`. This is a small synthetic demonstration, not a real Docling conversion benchmark, human timing, or OCR-accuracy comparison. No external datasets or upstream code are bundled.

## License and authorship
Original AI-assisted implementation and generated fixtures. No license has been selected or granted for this draft. MIT is a suggested permissive license if the repository owner elects to release it. Poppler, ReportLab and Pillow are separate upstream tools/dependencies with their own licenses; none are redistributed here.
