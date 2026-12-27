#!/usr/bin/env python3
"""Read-only structural and text-presence check of an existing Docling PDF export."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

class InputError(ValueError):
    pass

def require(ok, message):
    if not ok:
        raise InputError(message)

def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result

def run(args):
    try:
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=45, check=False, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as e:
        raise InputError(f"{args[0]} could not complete: {e}") from e
    require(p.returncode == 0, f"{args[0]} exited {p.returncode}: {p.stderr.decode(errors='replace')[:300]}")
    return p.stdout

def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def count_pages(pdf):
    out = run(["pdfinfo", str(pdf)]).decode(errors="replace")
    match = re.search(r"^Pages:\s+(\d+)\s*$", out, re.M)
    require(match is not None, "pdfinfo did not report page count")
    n = int(match[1])
    require(1 <= n <= 10000, "expected 1–10,000 PDF pages")
    return n

def get_page_text(pdf, n):
    return run(["pdftotext", "-enc", "UTF-8", "-f", str(n), "-l", str(n),
                str(pdf), "-"]).decode("utf-8", errors="replace")

def dark_pixels(pdf, n):
    # Poppler writes a P5 graymap; no image library, no persisted page images.
    raw = run(["pdftoppm", "-f", str(n), "-l", str(n), "-scale-to", "256",
               "-gray", "-singlefile", str(pdf)])
    match = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255(?:\r\n|\s)", raw)
    require(match is not None, "unexpected grayscale render format")
    width, height = int(match[1]), int(match[2])
    pixels = raw[match.end():]
    require(width > 0 and height > 0 and width * height == len(pixels), "invalid grayscale render size")
    return sum(p < 245 for p in pixels)

def tokens(text):
    return Counter(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))

def plen(text):
    return len("".join(text.split()))

def parse_export(doc, n):
    require(isinstance(doc, dict) and doc.get("schema_name") == "DoclingDocument", "expected a DoclingDocument JSON file")
    require(isinstance(doc.get("pages"), dict), "missing pages map")
    pages = {}
    for key, value in doc["pages"].items():
        require(re.fullmatch(r"[1-9]\d*", key) is not None, "expected one-based PDF page keys")
        page = int(key)
        require(isinstance(value, dict) and type(value.get("page_no")) is int and value["page_no"] == page, f"page map mismatch: {key}")
        require(1 <= page <= n, f"export page {page} is outside source PDF")
        pages[page] = True
    chunks = {p: [] for p in range(1, n+1)}
    uncertainty = {p: [] for p in range(1, n+1)}
    notes = []
    seen = set()
    body = doc.get("body")
    require(isinstance(body, dict) and isinstance(body.get("children"), list), "missing body children")
    stack = list(reversed(body["children"]))
    while stack:
        ref = stack.pop()
        require(isinstance(ref, dict) and isinstance(ref.get("$ref"), str), "invalid body reference")
        name = ref["$ref"]
        m = re.fullmatch(r"#/([a-z_]+)/(0|[1-9]\d*)", name)
        require(m is not None, f"unsupported reference: {name}")
        kind, idx = m[1], int(m[2])
        items = doc.get(kind)
        require(isinstance(items, list) and idx < len(items), f"unresolved reference: {name}")
        require(name not in seen, f"cycle or repeated body reference: {name}")
        seen.add(name)
        item = items[idx]
        require(isinstance(item, dict), f"invalid item: {name}")
        require(item.get("self_ref") == name, f"self_ref mismatch: {name}")
        require(isinstance(item.get("children", []), list), f"invalid children: {name}")
        stack.extend(reversed(item.get("children", [])))
        # Restrict to body-reachable text and ordinary tables. Furniture and unreferenced
        # nodes must not make an empty main-content page look complete.
        if item.get("content_layer") == "furniture":
            continue
        text = ""
        if kind == "texts":
            text = item.get("text", "")
            require(isinstance(text, str), f"invalid text: {name}")
        elif kind == "tables":
            data = item.get("data", {})
            require(isinstance(data, dict) and isinstance(data.get("table_cells", []), list), f"invalid table: {name}")
            cells = data.get("table_cells", [])
            require(all(isinstance(c, dict) and isinstance(c.get("text", ""), str) for c in cells), f"invalid cell: {name}")
            text = " ".join(c.get("text", "") for c in cells)
        if not text.strip():
            continue
        prov = item.get("prov", [])
        require(isinstance(prov, list), f"invalid provenance: {name}")
        if not prov:
            notes.append(f"Text-bearing item lacks page provenance: {name}")
            continue
        refs = set()
        for pr in prov:
            require(isinstance(pr, dict) and type(pr.get("page_no")) is int and 1 <= pr["page_no"] <= n, f"invalid page provenance: {name}")
            refs.add(pr["page_no"])
        if len(refs) == 1:
            chunks[next(iter(refs))].append(text)
        elif kind == "texts":
            # Each fragment must carry a valid, nonempty range; no double-credit
            # of a single whole text block to multiple source pages.
            spans = []
            for pr in prov:
                span = pr.get("charspan")
                if not (isinstance(span, list) and len(span) == 2 and
                        all(type(x) is int for x in span) and 0 <= span[0] < span[1] <= len(text)):
                    spans = []
                    break
                spans.append((span[0], span[1], pr["page_no"]))
            spans.sort()
            if (spans and item.get("orig", text) == text and spans[0][0] == 0
                    and spans[-1][1] == len(text)
                    and all(a[1] <= b[0] and not text[a[1]:b[0]].strip()
                            for a,b in zip(spans, spans[1:]))):
                for lo, hi, page in spans:
                    chunks[page].append(text[lo:hi])
            else:
                for page in refs:
                    uncertainty[page].append("AMBIGUOUS_MULTIPAGE_TEXT")
        else:
            for page in refs:
                uncertainty[page].append("AMBIGUOUS_MULTIPAGE_TABLE")
    # Other content types (forms, charts, equations, etc.) are not proof of complete text.
    return pages, chunks, uncertainty, notes

def audit(pdf, exported, allow_blank=(), min_token_coverage=0.5):
    pdf, exported = Path(pdf).resolve(), Path(exported).resolve()
    n = count_pages(pdf)
    require(all(type(x) is int and 1 <= x <= n for x in allow_blank), "blank exemption outside source pages")
    require(0 <= min_token_coverage <= 1, "token coverage must be between 0 and 1")
    doc = json.loads(exported.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    pages, chunks, uncertainty, notes = parse_export(doc, n)
    records = []
    for p in range(1, n+1):
        native = get_page_text(pdf, p)
        out = " ".join(chunks[p])
        native_n, out_n = plen(native), plen(out)
        in_tokens, out_tokens = tokens(native), tokens(out)
        total = sum(in_tokens.values())
        overlap = (sum((in_tokens & out_tokens).values()) / total) if total else None
        flags = list(uncertainty[p])
        ink = None
        if p not in pages:
            flags.append("MISSING_PAGE_RECORD")
        if out_n == 0:
            if native_n:
                flags.append("SOURCE_TEXT_MISSING")
            else:
                ink = dark_pixels(pdf,p)
                if ink:
                    flags.append("VISIBLE_MARKS_WITHOUT_TEXT")
                elif p not in allow_blank:
                    flags.append("BLANK_LOOKING_UNCONFIRMED")
        elif total >= 5 and overlap < min_token_coverage:
            flags.append("LOW_NATIVE_TOKEN_OVERLAP")
        if p in allow_blank and (out_n or native_n or ink):
            flags.append("BLANK_EXEMPTION_CONFLICT")
        records.append({
            "page": p, "page_record_present": p in pages,
            "source_native_characters": native_n, "export_body_characters": out_n,
            "native_token_overlap": round(overlap, 4) if overlap is not None else None,
            "dark_pixels_256px": ink, "flags": flags,
            "note": ("No native text; OCR correctness not assessed." if out_n and not native_n else
                     "Blank-looking page explicitly accepted." if p in allow_blank and not flags and not out_n else None)
        })
    return {"schema": "page-audit-report/1", "source_sha256": digest(pdf),
            "export_sha256": digest(exported), "page_count": n, "notes": notes,
            "verdict": "REVIEW" if notes or any(r["flags"] for r in records) else "NO_COVERAGE_RED_FLAGS",
            "pages": records}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("docling_json")
    parser.add_argument("--allow-blank", metavar="PAGE", action="append", type=int, default=[])
    parser.add_argument("--min-token-coverage", type=float, default=0.5)
    args = parser.parse_args(argv)
    try:
        report = audit(args.pdf,args.docling_json,args.allow_blank,args.min_token_coverage)
    except (InputError, OSError, UnicodeError, json.JSONDecodeError) as e:
        print(f"Page Audit: {e}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["verdict"] == "REVIEW")

if __name__ == "__main__":
    sys.exit(main())
