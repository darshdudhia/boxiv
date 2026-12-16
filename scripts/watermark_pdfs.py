#!/usr/bin/env python3
"""Stamp a small footer line on every PDF under static/ (idempotent).

Usage:
    pip install pypdf reportlab
    python scripts/watermark_pdfs.py                 # all of static/
    python scripts/watermark_pdfs.py static/boxiv/inbo --footer "Archived on boxiv.vercel.app"
    python scripts/watermark_pdfs.py --dry-run

Already-stamped files carry a /BoxivWatermark entry in their metadata and are skipped,
so it is safe to re-run after adding new papers.
"""
import argparse, io, sys
from pathlib import Path
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.lib.colors import Color

import pypdf.filters as _F
_F.MAX_ARRAY_BASED_STREAM_OUTPUT_LENGTH = 10**8  # some scanned PDFs exceed the defaults
try:
    import pypdf.generic._data_structures as _DS
    _DS.CONTENT_STREAM_ARRAY_MAX_LENGTH = 10**6
except Exception:
    pass

MARK = "/BoxivWatermark"

def stamp_page(w, h, footer):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setFillColor(Color(0.35, 0.35, 0.35, alpha=0.8))
    c.setFont("Helvetica", 6.5)
    c.drawCentredString(w / 2, 8, footer)
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]

def process(path: Path, footer, dry):
    try:
        r = PdfReader(str(path))
        if r.is_encrypted:
            r.decrypt("")
        if MARK in (r.metadata or {}):
            return "skip (already stamped)"
        if dry:
            return "would stamp"
        w = PdfWriter(clone_from=r)
        cache = {}
        for p in w.pages:
            box = p.mediabox
            key = (float(box.width), float(box.height))
            if key not in cache:
                cache[key] = stamp_page(*key, footer)
            s = cache[key]
            p.merge_page(s, over=True)
            p.compress_content_streams()
        try:
            w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
        except Exception:
            pass  # optional size optimisation; a few odd PDFs trip it
        meta = {k: v for k, v in (r.metadata or {}).items()}
        meta[MARK] = footer
        w.add_metadata(meta)
        tmp = path.with_suffix(".pdf.tmp")
        with open(tmp, "wb") as f:
            w.write(f)
        tmp.replace(path)
        return "stamped"
    except Exception as e:  # corrupt / unusual PDFs: leave untouched
        return f"FAILED ({type(e).__name__}: {e})"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default="static")
    ap.add_argument("--footer", default="Archived on boxiv.vercel.app - original © organisers")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    files = sorted(Path(a.root).rglob("*.pdf"))
    bad = 0
    for f in files:
        res = process(f, a.footer, a.dry_run)
        bad += res.startswith("FAILED")
        print(f"{res:28} {f}")
    print(f"\n{len(files)} files, {bad} failed")
    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    main()
