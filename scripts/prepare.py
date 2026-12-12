#!/usr/bin/env python3
"""prepare.py — inventory input materials, extract source text and evidence blocks,
write a reading manifest and an empty answer skeleton, and persist an honest early
partial result.json. Standard library only; pdftotext used when available for PDFs.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.1.0"

TEXT_EXTS = {".txt", ".md", ".markdown", ".json", ".csv", ".tsv", ".yaml", ".yml",
             ".py", ".log", ".xml", ".html", ".bib", ".tex", ".tsv"}
TABULAR_EXTS = {".csv", ".tsv"}
BINARY_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".svg",
               ".pdf", ".docx", ".xlsx", ".pptx", ".eps"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".eps"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "")).strip()


def iter_text_files(files):
    for p in files:
        if p.suffix.lower() in TEXT_EXTS:
            yield p


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def extract_docx(path: Path) -> str:
    parts = []
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n == "word/document.xml"]
        if not names:
            return ""
        root = z.read(names[0])
    import xml.etree.ElementTree as ET
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    tree = ET.fromstring(root)
    for t in tree.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"):
        if t.text:
            parts.append(t.text)
    return "\n".join(parts)


def extract_xlsx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        shared = ""
        for n in ("xl/sharedStrings.xml", "xl/sharedstrings.xml"):
            if n in z.namelist():
                shared = z.read(n)
                break
        sheets = [n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]
        out = []
        import xml.etree.ElementTree as ET
        if shared:
            ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            root = ET.fromstring(shared)
            si = []
            for item in root.iter(f"{{{ns}}}si"):
                si.append("".join(t.text or "" for t in item.iter(f"{{{ns}}}t")))
        else:
            si = []
        for sname in sorted(sheets):
            root = ET.fromstring(z.read(sname))
            for row in root.iter(f"{{http://schemas.openxmlformats.org/spreadsheetml/2006/main}}row"):
                cells = []
                for c in row.iter(f"{{http://schemas.openxmlformats.org/spreadsheetml/2006/main}}c"):
                    t = c.get("t")
                    if t == "s":
                        idx = c.find(f"{{http://schemas.openxmlformats.org/spreadsheetml/2006/main}}v")
                        val = int(idx.text) if idx is not None and idx.text else -1
                        cells.append(si[val] if 0 <= val < len(si) else "")
                    else:
                        v = c.find(f"{{http://schemas.openxmlformats.org/spreadsheetml/2006/main}}v")
                        cells.append(v.text if v is not None and v.text else "")
                if any(x.strip() for x in cells):
                    out.append("\t".join(cells))
        return "\n".join(out)


def extract_pptx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        slides = sorted([n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                        key=lambda n: int(re.search(r"slide(\d+)", n).group(1)))
        import xml.etree.ElementTree as ET
        A = "http://schemas.openxmlformats.org/drawingml/2006/main"
        out = []
        for s in slides:
            root = ET.fromstring(z.read(s))
            texts = [t.text for t in root.iter(f"{{{A}}}t") if t.text]
            if texts:
                out.append(" | ".join(texts))
        return "\n".join(out)


def extract_svg(path: Path) -> tuple[str, list[dict]]:
    """Extract text elements and semantic gids from an editable SVG.

    Returns (joined text, blocks) so an edit task can cite the existing figure's
    labels/structure by verbatim quote instead of re-describing pixels.
    """
    raw = path.read_text(encoding="utf-8", errors="replace")
    gids = re.findall(r'<g id="([^"]+)"', raw)
    texts = re.findall(r'<text[^>]*>(.*?)</text>', raw, flags=re.S)
    clean = [re.sub(r"<[^>]+>", "", t) for t in texts]
    clean = [re.sub(r"\s+", " ", c).strip() for c in clean if c.strip()]
    blocks = [{"locator": f"svg-t{i}", "text": c} for i, c in enumerate(clean, 1)]
    return "\n".join(clean), blocks, gids


def extract_pdf(path: Path, workdir: Path) -> tuple[str, list[dict]]:
    """Return (joined text, per-page blocks). Uses pdftotext when available."""
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True, timeout=120)
        if proc.returncode == 0:
            text = proc.stdout.decode("utf-8", errors="replace")
            pages = re.split(r"\f", text)
            blocks = []
            for i, pg in enumerate(pages, 1):
                if pg.strip():
                    blocks.append({"page": i, "text": pg.strip()})
            return text, blocks
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return "", []


def split_blocks(text: str, locator_kind: str) -> list[dict]:
    blocks = []
    # Prefer paragraph blocks; fall back to lines.
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if paras:
        for i, p in enumerate(paras, 1):
            blocks.append({"locator": f"{locator_kind}{i}", "text": p})
    else:
        for i, ln in enumerate(text.splitlines(), 1):
            if ln.strip():
                blocks.append({"locator": f"{locator_kind}{i}", "text": ln.strip()})
    return blocks


def try_ocr(path: Path) -> tuple[str, str]:
    """Extract text from a raster image via whatever OCR is available at runtime.

    Prefers the platform `tesseract` CLI (ocr-tool), falls back to `pytesseract`.
    Returns (text, backend_label); text is "" when no backend or no output.
    Never fabricates text when OCR is unavailable.
    """
    # 1. tesseract CLI: try English+Chinese then English only.
    for langs in ("eng+chi_sim", "eng"):
        try:
            proc = subprocess.run(["tesseract", str(path), "stdout", "-l", langs],
                                  capture_output=True, text=True, timeout=180)
        except FileNotFoundError:
            break  # tesseract binary missing; fall through to pytesseract
        except Exception:
            continue  # transient; try next language
        out = (proc.stdout or "").strip()
        if proc.returncode == 0 and out:
            return out, f"tesseract:{langs}"
    # 2. pytesseract + Pillow wrapper.
    try:
        import pytesseract
        from PIL import Image
        out = (pytesseract.image_to_string(Image.open(path), lang="eng") or "").strip()
        if out:
            return out, "pytesseract:eng"
    except Exception:
        pass
    return "", "ocr_unavailable"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--skill-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--output-dir", required=True)
    args = ap.parse_args(argv)

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"

    errors: list[dict] = []
    warnings: list[dict] = []
    case_id = None
    output_contract = None

    if not case_path.is_file():
        errors.append({"kind": "missing_case_json", "detail": str(case_path)})
    else:
        try:
            case = json.loads(read_text(case_path))
            case_id = case.get("case_id") or case.get("id")
            output_contract = case.get("output_contract")
        except Exception as exc:
            errors.append({"kind": "case_json_invalid", "detail": str(exc)})

    task_md = ""
    if task_path.is_file():
        task_md = read_text(task_path)

    # Enumerate material files (everything except case.json/task.md).
    all_files = sorted([p for p in input_dir.rglob("*") if p.is_file()
                        and p.name not in ("case.json", "task.md")
                        and ".git" not in p.parts and "__pycache__" not in p.parts])

    sources: list[dict] = []
    blocks: list[dict] = []
    images: list[dict] = []

    for idx, p in enumerate(all_files, 1):
        rel = p.relative_to(input_dir).as_posix()
        sid = f"src-{idx:02d}"
        digest = sha256(p)
        ext = p.suffix.lower()
        if ext in IMAGE_EXTS and ext != ".pdf":
            ocr_text, backend = try_ocr(p)
            if ocr_text:
                sources.append({"source_id": sid, "file": rel, "role": "material",
                                "kind": "image-ocr", "sha256": digest,
                                "chars": len(ocr_text), "ocr_backend": backend})
                for b in split_blocks(ocr_text, "ocrL"):
                    blocks.append({"source_id": sid, "locator": b["locator"],
                                   "section": None, "text": b["text"]})
            else:
                images.append({"source_id": sid, "file": rel, "sha256": digest,
                               "note": f"binary image; no text layer; OCR backend: {backend}. "
                                       "Describe or edit only via task/vision evidence."})
            continue
        if ext == ".pdf":
            text, page_blocks = extract_pdf(p, work_dir)
            if text:
                sources.append({"source_id": sid, "file": rel, "role": "material",
                                "kind": "pdf", "sha256": digest, "chars": len(text)})
                for b in page_blocks:
                    blocks.append({"source_id": sid, "locator": f"page {b['page']}",
                                   "section": None, "text": b["text"]})
            else:
                warnings.append({"kind": "pdf_text_unavailable", "source_id": sid,
                                 "file": rel,
                                 "detail": "pdftotext unavailable or produced no text; use pdf-render/OCR tool if text is required."})
            continue
        if ext == ".svg":
            text, svg_blocks, gids = extract_svg(p)
            if not text:
                warnings.append({"kind": "empty_svg", "source_id": sid, "file": rel})
                continue
            sources.append({"source_id": sid, "file": rel, "role": "material",
                            "kind": "svg", "sha256": digest, "chars": len(text),
                            "gids": gids})
            for b in svg_blocks:
                blocks.append({"source_id": sid, "locator": b["locator"],
                               "section": None, "text": b["text"]})
            continue
        if ext == ".docx":
            text = extract_docx(p)
            kind = "docx"
        elif ext == ".xlsx":
            text = extract_xlsx(p)
            kind = "xlsx"
        elif ext == ".pptx":
            text = extract_pptx(p)
            kind = "pptx"
        elif ext in TEXT_EXTS:
            text = read_text(p)
            kind = "text"
        else:
            warnings.append({"kind": "unhandled_file_type", "source_id": sid,
                             "file": rel, "detail": ext})
            continue
        if not text.strip():
            warnings.append({"kind": "empty_text", "source_id": sid, "file": rel})
            continue
        sources.append({"source_id": sid, "file": rel, "role": "material",
                        "kind": kind, "sha256": digest, "chars": len(text)})
        for b in split_blocks(text, "L"):
            blocks.append({"source_id": sid, "locator": b["locator"],
                           "section": None, "text": b["text"]})

    manifest = {
        "skill_version": VERSION,
        "created_at": now_iso(),
        "case_id": case_id,
        "output_contract": output_contract,
        "task_md": task_md,
        "task_sha256": sha256(task_path) if task_path.is_file() else None,
        "case_sha256": sha256(case_path) if case_path.is_file() else None,
        "sources": sources,
        "blocks": blocks,
        "images": images,
        "warnings": warnings,
        "errors": errors,
    }
    (work_dir / "reading-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    skeleton = {
        "case_id": case_id,
        "figure_type": "relationship_schematic",
        "title": "",
        "caption": "",
        "orientation": "auto",
        "entities": [],
        "relations": [],
        "containment": [],
        "legend": {"items": []},
        "data": None,
        "changes": [],
        "notes": "",
        "uncertainty": [],
        "conflicts": [],
    }
    (work_dir / "agent_answer.skeleton.json").write_text(
        json.dumps(skeleton, ensure_ascii=False, indent=2), encoding="utf-8")

    # Early honest partial result.json.
    result = {
        "case_id": case_id,
        "status": "partial",
        "skill_version": VERSION,
        "created_at": now_iso(),
        "stage": "prepared",
        "artifacts": {},
        "sources": sources,
        "uncertainty": ["Agent answer not yet written; prepare stage only."],
        "errors": errors,
        "limitations": ["Prepare stage has not yet produced figure outputs."],
        "warnings": warnings,
        "output_contract_original": output_contract,
        "output_contract_coverage": [],
        "input": {"directory_role": "supplied input", "files": {}},
    }
    (output_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"status": "prepared", "case_id": case_id,
                      "sources": len(sources), "blocks": len(blocks),
                      "images": len(images), "errors": len(errors),
                      "warnings": len(warnings)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
