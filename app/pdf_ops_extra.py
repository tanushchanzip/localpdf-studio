"""Modern offline PDF operations: redaction, visual/text diff, deep inspection, sanitize, flatten, crop, color transforms, repair, and batch processing."""

from __future__ import annotations

import base64
import difflib
import json
import os
import re
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
import pymupdf

from app import gpu_accel, pdf_ops

PII_PRESETS: dict[str, str] = {
    "email": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
    "phone": r"(?:\+?\d{1,3}[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]?\d{3}[-.\s]?\d{4}",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "credit_card": r"\b(?:\d{4}[-\s]?){3}\d{4}\b",
    "ipv4": r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b",
    "date": r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b",
}

_SAVE_CLEAN_OPTS: dict[str, Any] = {
    "garbage": 4,
    "clean": True,
    "deflate": True,
    "deflate_images": True,
    "deflate_fonts": True,
    "use_objstms": True,
}


def _open_unlocked_pdf(input_path: str) -> pymupdf.Document:
    """Open a PDF and raise ValueError if unreadable or password-protected."""
    try:
        doc = pymupdf.open(input_path)
    except Exception as exc:
        raise ValueError(f"Could not open PDF: {exc}") from exc
    if doc.needs_pass:
        doc.close()
        raise ValueError("PDF is password-protected. Unlock it first.")
    return doc


def _contrasting_text_color(fill_rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """Return white or black text color for high contrast against fill_rgb."""
    luminance = 0.299 * fill_rgb[0] + 0.587 * fill_rgb[1] + 0.114 * fill_rgb[2]
    return (1.0, 1.0, 1.0) if luminance < 0.5 else (0.0, 0.0, 0.0)


def _rect_overlap_ratio(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    """Return intersection area divided by smaller rect area."""
    inter = a & b
    if inter.is_empty:
        return 0.0
    min_area = min(a.get_area(), b.get_area())
    return (inter.get_area() / min_area) if min_area > 0 else 0.0


def _collect_redact_rects(
    page: pymupdf.Page,
    literal_terms: list[str],
    compiled_regexes: list[re.Pattern[str]],
    case_sensitive: bool,
) -> list[pymupdf.Rect]:
    """Find deduplicated, slightly vertically inset redaction rectangles on a page."""
    candidates: list[str] = list(literal_terms)
    if compiled_regexes:
        page_text = page.get_text("text")
        seen_matches: set[str] = set()
        for pat in compiled_regexes:
            for match in pat.finditer(page_text):
                val = match.group(0).strip()
                if val and val not in seen_matches:
                    seen_matches.add(val)
                    candidates.append(val)

    accepted: list[pymupdf.Rect] = []
    seen_terms: set[str] = set()
    for term in candidates:
        if not term or term in seen_terms:
            continue
        seen_terms.add(term)
        hits = page.search_for(term, quads=False)
        for rect in hits:
            if rect.is_empty or rect.width <= 0.5 or rect.height <= 0.5:
                continue
            if case_sensitive:
                clip = rect + (-1.5, -1.5, 1.5, 1.5)
                clip_text = page.get_text("text", clip=clip)
                norm_clip = " ".join(clip_text.split())
                norm_term = " ".join(term.split())
                if term not in clip_text and norm_term not in norm_clip:
                    continue
            # Shrink height slightly (~8% total) to avoid clipping adjacent dense lines
            dh = min(2.0, rect.height * 0.04) if rect.height > 4.0 else 0.0
            adj = pymupdf.Rect(rect.x0, rect.y0 + dh, rect.x1, rect.y1 - dh)
            if any(_rect_overlap_ratio(adj, prev) > 0.85 for prev in accepted):
                continue
            accepted.append(adj)
    return accepted


def redact_pdf(
    input_path: str,
    output_path: str,
    keywords: str = "",
    regex_patterns: str = "",
    presets: str = "",
    case_sensitive: bool = False,
    fill_color: str = "#000000",
    replacement_text: str = "",
    bake_forms: bool = True,
    scrub_metadata: bool = False,
    pages: str = "all",
) -> dict[str, Any]:
    """Permanently redact matching keywords, regex patterns, and PII presets from a PDF."""
    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)

    literal_terms = [
        part.strip()
        for line in (keywords or "").splitlines()
        for part in line.split(",")
        if part.strip()
    ]
    preset_keys = [
        p.strip().lower()
        for p in re.split(r"[,\s]+", presets or "")
        if p.strip()
    ]
    raw_patterns: list[str] = []
    for key in preset_keys:
        if key not in PII_PRESETS:
            raise ValueError(f"Unknown PII preset '{key}'. Valid presets: {', '.join(PII_PRESETS)}")
        raw_patterns.append(PII_PRESETS[key])
    for line in (regex_patterns or "").splitlines():
        pat_s = line.strip()
        if pat_s:
            raw_patterns.append(pat_s)

    if not literal_terms and not raw_patterns:
        raise ValueError("Provide at least one keyword, regex pattern, or PII preset to redact.")

    flags = 0 if case_sensitive else re.IGNORECASE
    compiled_regexes: list[re.Pattern[str]] = []
    for pat_s in raw_patterns:
        try:
            compiled_regexes.append(re.compile(pat_s, flags=flags))
        except re.error as exc:
            raise ValueError(f"Invalid regex pattern '{pat_s}': {exc}") from exc

    fill_rgb = pdf_ops._hex_to_rgb_float(fill_color)
    text_rgb = _contrasting_text_color(fill_rgb)
    repl = replacement_text.strip() if replacement_text else None

    doc = _open_unlocked_pdf(input_path)
    redacted_count = 0
    pages_redacted = 0
    try:
        if bake_forms:
            doc.bake(annots=False, widgets=True)

        indices = pdf_ops.parse_page_ranges(pages, doc.page_count)
        for idx in indices:
            page = doc[idx]
            rects = _collect_redact_rects(page, literal_terms, compiled_regexes, case_sensitive)
            if not rects:
                continue
            pages_redacted += 1
            for rect in rects:
                fsize = max(5.0, min(11.0, rect.height * 0.72))
                page.add_redact_annot(
                    rect,
                    text=repl,
                    fontsize=fsize,
                    fill=fill_rgb,
                    text_color=text_rgb,
                    cross_out=False,
                )
                redacted_count += 1
            page.apply_redactions(images=2, graphics=1, text=0)

        if scrub_metadata:
            doc.scrub(
                attached_files=False,
                clean_pages=False,
                embedded_files=False,
                hidden_text=False,
                javascript=False,
                metadata=True,
                redactions=False,
                remove_links=False,
                reset_fields=False,
                reset_responses=False,
                thumbnails=True,
                xml_metadata=True,
            )
            doc.set_metadata({})
            doc.del_xml_metadata()

        page_count = doc.page_count
        doc.save(
            output_path,
            preserve_metadata=0 if scrub_metadata else 1,
            **_SAVE_CLEAN_OPTS,
        )
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "redacted_count": redacted_count,
        "pages_redacted": pages_redacted,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def _pad_to_canvas(img: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    """Pad an RGB image with white pixels up to (target_h, target_w)."""
    h, w = img.shape[:2]
    if h == target_h and w == target_w:
        return img
    canvas = np.full((target_h, target_w, 3), 255, dtype=np.uint8)
    canvas[:h, :w] = img
    return canvas


def _encode_png_bytes(rgb_img: np.ndarray) -> bytes:
    """Encode an RGB uint8 numpy image to PNG bytes."""
    bgr = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".png", bgr)
    if not ok:
        raise RuntimeError("Failed to encode PNG image.")
    return buf.tobytes()


def _compute_visual_diff(
    img_a: np.ndarray,
    img_b: np.ndarray,
    use_gpu: bool,
    gpu_info: dict[str, Any],
) -> tuple[np.ndarray, float, str]:
    """Compute a color-coded visual diff RGB image (red=removed from A, green=added in B)."""
    target_h = max(img_a.shape[0], img_b.shape[0])
    target_w = max(img_a.shape[1], img_b.shape[1])
    pad_a = _pad_to_canvas(img_a, target_h, target_w)
    pad_b = _pad_to_canvas(img_b, target_h, target_w)

    use_umat = bool(use_gpu and gpu_info.get("opencl_available"))
    provider = f"OpenCL ({gpu_info['gpu_name']})" if use_umat else "CPU"

    ua: Any = cv2.UMat(pad_a) if use_umat else pad_a
    ub: Any = cv2.UMat(pad_b) if use_umat else pad_b

    ga_u = cv2.cvtColor(ua, cv2.COLOR_RGB2GRAY)
    gb_u = cv2.cvtColor(ub, cv2.COLOR_RGB2GRAY)
    diff_u = cv2.absdiff(ga_u, gb_u)
    _, mask_u = cv2.threshold(diff_u, 18, 255, cv2.THRESH_BINARY)

    ga = ga_u.get() if isinstance(ga_u, cv2.UMat) else ga_u
    gb = gb_u.get() if isinstance(gb_u, cv2.UMat) else gb_u
    mask = mask_u.get() if isinstance(mask_u, cv2.UMat) else mask_u

    changed_pixels = int(np.count_nonzero(mask))
    diff_ratio = changed_pixels / max(1, mask.size)

    # Dimmed grayscale backdrop for clear contrast
    base_gray = np.clip((gb.astype(np.float32) * 0.35) + 165.0, 0, 255).astype(np.uint8)
    out = np.stack([base_gray, base_gray, base_gray], axis=-1)

    diff_bool = mask > 0
    if np.any(diff_bool):
        removed = diff_bool & (ga.astype(np.int16) + 18 < gb.astype(np.int16))
        added = diff_bool & (gb.astype(np.int16) + 18 < ga.astype(np.int16))
        both = diff_bool & ~removed & ~added
        out[removed] = (220, 38, 38)    # Crimson: removed from A
        out[added] = (22, 163, 74)      # Emerald: added in B
        out[both] = (234, 88, 12)       # Amber: modified pixels

    return out, diff_ratio, provider


def compare_pdfs(
    input_path_a: str,
    input_path_b: str,
    output_path: str | None = None,
    mode: str = "json",
    dpi: int = 120,
    include_visual: bool = True,
    use_gpu: bool = True,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Compare two PDFs page-by-page across text and pixels; return JSON or write PDF/Markdown report."""
    mode_clean = (mode or "json").lower()
    if mode_clean not in ("json", "pdf", "md"):
        raise ValueError("mode must be 'json', 'pdf', or 'md'.")
    if mode_clean in ("pdf", "md") and not output_path:
        raise ValueError(f"output_path is required when mode='{mode_clean}'.")

    t0 = time.perf_counter()
    size_a = os.path.getsize(input_path_a)
    size_b = os.path.getsize(input_path_b)
    dpi_val = max(72, min(300, int(dpi)))
    zoom = dpi_val / 72.0
    matrix = pymupdf.Matrix(zoom, zoom)

    gpu_info = gpu_accel.get_gpu_info()
    gpu_provider = "CPU"
    need_visual = bool(include_visual or mode_clean == "pdf")

    doc_a = _open_unlocked_pdf(input_path_a)
    doc_b = _open_unlocked_pdf(input_path_b)
    diff_pdf = pymupdf.open() if mode_clean == "pdf" else None
    try:
        pages_a = doc_a.page_count
        pages_b = doc_b.page_count
        max_pages = max(1, max(pages_a, pages_b))
        name_a = Path(input_path_a).name
        name_b = Path(input_path_b).name

        page_entries: list[dict[str, Any]] = []
        total_added = 0
        total_removed = 0
        changed_pages = 0
        sim_sum = 0.0

        for idx in range(max_pages):
            p_num = idx + 1
            if progress_cb:
                progress_cb(idx, max_pages, f"Comparing page {p_num} of {max_pages}...")

            text_a = doc_a[idx].get_text("text").strip() if idx < pages_a else ""
            text_b = doc_b[idx].get_text("text").strip() if idx < pages_b else ""
            lines_a = text_a.splitlines()
            lines_b = text_b.splitlines()

            matcher = difflib.SequenceMatcher(None, lines_a, lines_b)
            text_sim = 1.0 if (not lines_a and not lines_b and idx < pages_a and idx < pages_b) else matcher.ratio()
            diff_lines = list(
                difflib.unified_diff(
                    lines_a,
                    lines_b,
                    fromfile=f"{name_a} (p.{p_num})",
                    tofile=f"{name_b} (p.{p_num})",
                    lineterm="",
                )
            )
            added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
            removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
            total_added += added
            total_removed += removed

            visual_ratio = 0.0
            vis_b64: str | None = None
            a_b64: str | None = None
            b_b64: str | None = None

            if need_visual:
                if idx < pages_a:
                    pix_a = doc_a[idx].get_pixmap(matrix=matrix, alpha=False)
                    arr_a = pdf_ops._pixmap_to_rgb_array(pix_a)
                else:
                    arr_a = None
                if idx < pages_b:
                    pix_b = doc_b[idx].get_pixmap(matrix=matrix, alpha=False)
                    arr_b = pdf_ops._pixmap_to_rgb_array(pix_b)
                else:
                    arr_b = None

                if arr_a is None and arr_b is not None:
                    arr_a = np.full_like(arr_b, 255)
                elif arr_b is None and arr_a is not None:
                    arr_b = np.full_like(arr_a, 255)
                elif arr_a is None and arr_b is None:
                    arr_a = np.full((200, 150, 3), 255, dtype=np.uint8)
                    arr_b = np.full((200, 150, 3), 255, dtype=np.uint8)

                vis_arr, visual_ratio, gpu_provider = _compute_visual_diff(arr_a, arr_b, use_gpu, gpu_info)
                png_vis = _encode_png_bytes(vis_arr)
                png_a = _encode_png_bytes(arr_a)
                png_b = _encode_png_bytes(arr_b)

                if mode_clean == "json":
                    vis_b64 = base64.b64encode(png_vis).decode("ascii")
                    a_b64 = base64.b64encode(png_a).decode("ascii")
                    b_b64 = base64.b64encode(png_b).decode("ascii")
                elif diff_pdf is not None:
                    page_w, page_h = 1200.0, 620.0
                    dpage = diff_pdf.new_page(width=page_w, height=page_h)
                    dpage.draw_rect(pymupdf.Rect(0, 0, page_w, 46), color=None, fill=(0.94, 0.96, 0.98))
                    header = (
                        f"Page {p_num}   |   Text Similarity: {text_sim * 100:.1f}%   |   "
                        f"+{added} / -{removed} lines   |   Visual Diff: {visual_ratio * 100:.2f}%"
                    )
                    dpage.insert_text((18, 29), header, fontsize=12, fontname="helv", color=(0.08, 0.11, 0.16))
                    boxes = [
                        (f"A: {name_a}", png_a, pymupdf.Rect(16, 72, 396, 604), (0.78, 0.82, 0.87)),
                        (
                            "Visual Diff (Red=Removed, Green=Added)",
                            png_vis,
                            pymupdf.Rect(410, 72, 790, 604),
                            (0.86, 0.2, 0.2) if visual_ratio > 0.0005 else (0.78, 0.82, 0.87),
                        ),
                        (f"B: {name_b}", png_b, pymupdf.Rect(804, 72, 1184, 604), (0.78, 0.82, 0.87)),
                    ]
                    for label, img_bytes, rect, border in boxes:
                        dpage.insert_text((rect.x0, 64), label, fontsize=9.5, fontname="helv", color=(0.25, 0.3, 0.38))
                        dpage.draw_rect(rect, color=border, width=1.0)
                        dpage.insert_image(rect + (2, 2, -2, -2), stream=img_bytes, keep_proportion=True)

            page_changed = bool(added or removed or idx >= pages_a or idx >= pages_b or visual_ratio > 0.0005)
            if page_changed:
                changed_pages += 1
            if not lines_a and not lines_b:
                eff_sim = 0.0 if (idx >= pages_a or idx >= pages_b) else max(0.0, 1.0 - visual_ratio)
            else:
                eff_sim = text_sim
            sim_sum += eff_sim

            page_entries.append(
                {
                    "page": p_num,
                    "similarity": round(eff_sim, 4),
                    "changed": page_changed,
                    "diff_unified": "\n".join(diff_lines),
                    "added": added,
                    "removed": removed,
                    "visual_diff_ratio": round(visual_ratio, 4),
                    "visual_diff_b64": vis_b64,
                    "page_a_b64": a_b64,
                    "page_b_b64": b_b64,
                }
            )
            if progress_cb:
                progress_cb(p_num, max_pages, f"Compared page {p_num} of {max_pages}")

        overall_sim = round(sim_sum / max_pages, 4)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        if mode_clean == "pdf" and diff_pdf is not None and output_path:
            diff_pdf.save(output_path, garbage=3, deflate=True, use_objstms=True)
            return {
                "original_size": size_a + size_b,
                "output_size": os.path.getsize(output_path),
                "page_count": diff_pdf.page_count,
                "changed_pages": changed_pages,
                "similarity": overall_sim,
                "added_lines": total_added,
                "removed_lines": total_removed,
                "gpu_provider": gpu_provider,
                "elapsed_ms": elapsed_ms,
            }

        if mode_clean == "md" and output_path:
            md_parts = [
                f"# PDF Comparison Report",
                "",
                f"- **Document A:** `{name_a}` ({pages_a} pages)",
                f"- **Document B:** `{name_b}` ({pages_b} pages)",
                f"- **Overall Similarity:** {overall_sim * 100:.1f}%",
                f"- **Changed Pages:** {changed_pages} / {max_pages}",
                f"- **Lines:** +{total_added} added, -{total_removed} removed",
                "",
            ]
            for entry in page_entries:
                status = "Changed" if entry["changed"] else "Identical"
                md_parts.append(
                    f"## Page {entry['page']} ({status} — {entry['similarity'] * 100:.1f}% similar)"
                )
                md_parts.append("")
                if entry["diff_unified"]:
                    md_parts.append("```diff")
                    md_parts.append(entry["diff_unified"])
                    md_parts.append("```")
                else:
                    md_parts.append("_No text differences on this page._")
                md_parts.append("")
            md_text = "\n".join(md_parts)
            Path(output_path).write_text(md_text, encoding="utf-8")
            return {
                "original_size": size_a + size_b,
                "output_size": os.path.getsize(output_path),
                "page_count": max_pages,
                "changed_pages": changed_pages,
                "similarity": overall_sim,
                "added_lines": total_added,
                "removed_lines": total_removed,
                "gpu_provider": gpu_provider,
                "elapsed_ms": elapsed_ms,
                **pdf_ops.count_text_metrics(md_text),
            }

        return {
            "file_a": name_a,
            "file_b": name_b,
            "summary": {
                "pages_a": pages_a,
                "pages_b": pages_b,
                "total_pages": max_pages,
                "changed_pages": changed_pages,
                "similarity": overall_sim,
                "added_lines": total_added,
                "removed_lines": total_removed,
                "gpu_provider": gpu_provider,
                "elapsed_ms": elapsed_ms,
            },
            "pages": page_entries,
        }
    finally:
        if diff_pdf is not None:
            diff_pdf.close()
        doc_a.close()
        doc_b.close()


def _detect_javascript(doc: pymupdf.Document) -> bool:
    """Detect JavaScript actions in document catalog, pages, or annotations."""
    try:
        cat_xref = doc.pdf_catalog()
        for key in ("Names", "OpenAction", "AA"):
            ktype, val = doc.xref_get_key(cat_xref, key)
            if ktype != "null" and ("/JavaScript" in val or "/JS" in val):
                return True
            if ktype == "xref":
                ref_num = int(val.split()[0])
                obj_txt = doc.xref_object(ref_num)
                if "/JavaScript" in obj_txt or "/JS" in obj_txt:
                    return True
        for page in doc:
            for item in list(page.annots()) + list(page.widgets()):
                obj_txt = doc.xref_object(item.xref)
                if "/JavaScript" in obj_txt or "/JS" in obj_txt:
                    return True
    except Exception:
        return False
    return False


def inspect_pdf_deep(input_path: str, password: str = "") -> dict[str, Any]:
    """Return full PDF metadata, security/permissions, XMP, fonts, embedded files, and outline."""
    try:
        doc = pymupdf.open(input_path)
    except Exception as exc:
        raise ValueError(f"Could not open PDF: {exc}") from exc

    file_size = os.path.getsize(input_path)
    try:
        if doc.needs_pass:
            if password:
                if not doc.authenticate(password):
                    raise ValueError("Incorrect password.")
            else:
                return {
                    "page_count": 0,
                    "file_size": file_size,
                    "needs_password": True,
                    "is_encrypted": True,
                    "permissions": {"print": False, "copy": False, "modify": False, "annotate": False},
                    "metadata": {},
                    "has_xmp": False,
                    "xmp_xml": "",
                    "is_form_pdf": False,
                    "widget_count": 0,
                    "has_javascript": False,
                    "embedded_files": [],
                    "annot_count": 0,
                    "link_count": 0,
                    "fonts_sample": [],
                    "page_sizes": [],
                    "bookmarks": [],
                }

        perms = int(doc.permissions)
        raw_meta = doc.metadata or {}
        meta = {
            "format": raw_meta.get("format", ""),
            "title": raw_meta.get("title", ""),
            "author": raw_meta.get("author", ""),
            "subject": raw_meta.get("subject", ""),
            "keywords": raw_meta.get("keywords", ""),
            "creator": raw_meta.get("creator", ""),
            "producer": raw_meta.get("producer", ""),
            "creationDate": raw_meta.get("creationDate", ""),
            "modDate": raw_meta.get("modDate", ""),
            "encryption": raw_meta.get("encryption"),
        }
        xmp_xml = doc.get_xml_metadata() or ""
        has_xmp = bool(doc.xref_xml_metadata() > 0 and xmp_xml.strip())

        annot_count = 0
        link_count = 0
        widget_count = 0
        font_names: list[str] = []
        seen_fonts: set[str] = set()
        page_sizes: list[dict[str, Any]] = []

        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            page_sizes.append(
                {
                    "page": idx,
                    "width_pt": round(float(rect.width), 2),
                    "height_pt": round(float(rect.height), 2),
                    "rotation": int(page.rotation),
                }
            )
            annot_count += sum(1 for _ in page.annots())
            widget_count += sum(1 for _ in page.widgets())
            link_count += len(page.get_links())
            if len(font_names) < 50:
                for f in page.get_fonts(full=False):
                    fname = (f[3] or f[4] or "").strip()
                    if fname and fname not in seen_fonts:
                        seen_fonts.add(fname)
                        font_names.append(fname)
                        if len(font_names) >= 50:
                            break

        bookmarks = [
            {"level": int(lvl), "title": str(title), "page": int(pg)}
            for lvl, title, pg in doc.get_toc(simple=True)
        ]

        return {
            "page_count": doc.page_count,
            "file_size": file_size,
            "needs_password": False,
            "is_encrypted": bool(doc.is_encrypted),
            "permissions": {
                "print": bool(perms & pymupdf.PDF_PERM_PRINT),
                "copy": bool(perms & pymupdf.PDF_PERM_COPY),
                "modify": bool(perms & pymupdf.PDF_PERM_MODIFY),
                "annotate": bool(perms & pymupdf.PDF_PERM_ANNOTATE),
            },
            "metadata": meta,
            "has_xmp": has_xmp,
            "xmp_xml": xmp_xml,
            "is_form_pdf": bool(doc.is_form_pdf or widget_count > 0),
            "widget_count": widget_count,
            "has_javascript": _detect_javascript(doc),
            "embedded_files": list(doc.embfile_names()),
            "annot_count": annot_count,
            "link_count": link_count,
            "fonts_sample": font_names,
            "page_sizes": page_sizes,
            "bookmarks": bookmarks,
        }
    finally:
        doc.close()


def export_bookmarks(
    input_path: str,
    output_path: str | None = None,
    fmt: str = "json",
) -> dict[str, Any]:
    """Extract PDF bookmarks/outline as structured JSON or indented Markdown."""
    fmt_clean = (fmt or "json").lower()
    if fmt_clean not in ("json", "md"):
        raise ValueError("fmt must be 'json' or 'md'.")

    original_size = os.path.getsize(input_path)
    doc = _open_unlocked_pdf(input_path)
    try:
        page_count = doc.page_count
        bookmarks = [
            {"level": int(lvl), "title": str(title), "page": int(pg)}
            for lvl, title, pg in doc.get_toc(simple=True)
        ]
    finally:
        doc.close()

    if fmt_clean == "md":
        lines = [f"# Document Outline ({Path(input_path).name})", ""]
        if not bookmarks:
            lines.append("_No bookmarks or outline entries found in this PDF._")
        else:
            for item in bookmarks:
                indent = "  " * max(0, item["level"] - 1)
                lines.append(f"{indent}- {item['title']} _(Page {item['page']})_")
        md_text = "\n".join(lines) + "\n"
        if output_path:
            Path(output_path).write_text(md_text, encoding="utf-8")
        return {
            "count": len(bookmarks),
            "bookmarks": bookmarks,
            "markdown": md_text,
            "original_size": original_size,
            "output_size": os.path.getsize(output_path) if output_path else len(md_text.encode("utf-8")),
            "page_count": page_count,
            **pdf_ops.count_text_metrics(md_text),
        }

    payload = {"count": len(bookmarks), "bookmarks": bookmarks, "page_count": page_count}
    if output_path:
        Path(output_path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def sanitize_pdf(
    input_path: str,
    output_path: str,
    mode: str = "strip_all",
    strip_metadata: bool = True,
    strip_xmp: bool = True,
    strip_js: bool = True,
    strip_embedded: bool = True,
    strip_annotations: bool = False,
    strip_links: bool = False,
    strip_hidden_text: bool = False,
    title: str | None = None,
    author: str | None = None,
    subject: str | None = None,
    keywords: str | None = None,
) -> dict[str, Any]:
    """Strip metadata/XMP/JS/embedded files/annotations or edit Info metadata cleanly."""
    mode_clean = (mode or "strip_all").lower()
    if mode_clean not in ("strip_all", "metadata_only", "edit_metadata"):
        raise ValueError("mode must be 'strip_all', 'metadata_only', or 'edit_metadata'.")

    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    doc = _open_unlocked_pdf(input_path)
    sanitized_items: list[str] = []

    try:
        if mode_clean == "edit_metadata":
            meta = dict(doc.metadata or {})
            for key, val in (
                ("title", title),
                ("author", author),
                ("subject", subject),
                ("keywords", keywords),
            ):
                if val is not None:
                    meta[key] = val
                    sanitized_items.append(f"updated:{key}")
            doc.set_metadata(meta)
            if strip_xmp:
                doc.del_xml_metadata()
                sanitized_items.append("xmp")
            page_count = doc.page_count
            doc.save(output_path, garbage=3, deflate=True, use_objstms=True, preserve_metadata=1)
        elif mode_clean == "metadata_only":
            if strip_metadata:
                doc.set_metadata({})
                sanitized_items.append("metadata")
            if strip_xmp:
                doc.del_xml_metadata()
                sanitized_items.append("xmp")
            doc.scrub(
                attached_files=False,
                clean_pages=False,
                embedded_files=False,
                hidden_text=False,
                javascript=False,
                metadata=strip_metadata,
                redactions=False,
                remove_links=False,
                reset_fields=False,
                reset_responses=False,
                thumbnails=True,
                xml_metadata=strip_xmp,
            )
            sanitized_items.append("thumbnails")
            page_count = doc.page_count
            doc.save(
                output_path,
                preserve_metadata=0 if strip_metadata else 1,
                **_SAVE_CLEAN_OPTS,
            )
        else:
            if strip_annotations:
                removed_annots = 0
                for page in doc:
                    for annot in list(page.annots()):
                        page.delete_annot(annot)
                        removed_annots += 1
                if removed_annots:
                    sanitized_items.append(f"annotations({removed_annots})")

            doc.scrub(
                attached_files=strip_embedded,
                clean_pages=False,
                embedded_files=strip_embedded,
                hidden_text=strip_hidden_text,
                javascript=strip_js,
                metadata=strip_metadata,
                redactions=True,
                remove_links=strip_links,
                reset_fields=False,
                reset_responses=False,
                thumbnails=True,
                xml_metadata=strip_xmp,
            )
            if strip_metadata:
                doc.set_metadata({})
                sanitized_items.append("metadata")
            if strip_xmp:
                doc.del_xml_metadata()
                sanitized_items.append("xmp")
            if strip_js:
                sanitized_items.append("javascript")
            if strip_embedded:
                sanitized_items.append("embedded_files")
            if strip_links:
                sanitized_items.append("links")
            if strip_hidden_text:
                sanitized_items.append("hidden_text")

            page_count = doc.page_count
            doc.save(
                output_path,
                preserve_metadata=0 if strip_metadata else 1,
                **_SAVE_CLEAN_OPTS,
            )
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "sanitized_items": sanitized_items,
        "sanitized_summary": ", ".join(sanitized_items),
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def flatten_pdf(
    input_path: str,
    output_path: str,
    flatten_forms: bool = True,
    flatten_annots: bool = True,
    rasterize: bool = False,
    dpi: int = 150,
) -> dict[str, Any]:
    """Bake interactive form widgets and annotations into static content, optionally rasterizing pages."""
    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    doc = _open_unlocked_pdf(input_path)
    try:
        widgets_count = sum(1 for page in doc for _ in page.widgets())
        annots_count = sum(1 for page in doc for _ in page.annots())

        if flatten_forms or flatten_annots:
            doc.bake(annots=flatten_annots, widgets=flatten_forms)

        if not rasterize:
            page_count = doc.page_count
            doc.save(output_path, garbage=3, deflate=True, use_objstms=True)
        else:
            dpi_val = max(72, min(400, int(dpi)))
            matrix = pymupdf.Matrix(dpi_val / 72.0, dpi_val / 72.0)
            out_doc = pymupdf.open()
            try:
                for page in doc:
                    pix = page.get_pixmap(matrix=matrix, alpha=False)
                    new_page = out_doc.new_page(width=page.rect.width, height=page.rect.height)
                    new_page.insert_image(new_page.rect, stream=pix.tobytes("jpeg", jpg_quality=92))
                out_doc.set_metadata(doc.metadata or {})
                page_count = out_doc.page_count
                out_doc.save(output_path, garbage=3, deflate=True, use_objstms=True)
            finally:
                out_doc.close()
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "flattened_widgets": widgets_count if flatten_forms else 0,
        "flattened_annots": annots_count if flatten_annots else 0,
        "rasterized": bool(rasterize),
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def _detect_pixel_content_bbox(
    page: pymupdf.Page,
    use_gpu: bool,
    gpu_info: dict[str, Any],
) -> tuple[pymupdf.Rect | None, str]:
    """Find bounding box of non-white pixels on a rendered page in page.rect coordinates."""
    zoom = 96.0 / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    rgb = pdf_ops._pixmap_to_rgb_array(pix)
    use_umat = bool(use_gpu and gpu_info.get("opencl_available"))
    provider = f"OpenCL ({gpu_info['gpu_name']})" if use_umat else "CPU"

    u_img: Any = cv2.UMat(rgb) if use_umat else rgb
    gray_u = cv2.cvtColor(u_img, cv2.COLOR_RGB2GRAY)
    _, fg_u = cv2.threshold(gray_u, 246, 255, cv2.THRESH_BINARY_INV)
    fg = fg_u.get() if isinstance(fg_u, cv2.UMat) else fg_u

    coords = cv2.findNonZero(fg)
    if coords is None:
        return None, provider
    x, y, w, h = cv2.boundingRect(coords)
    inv_scale = 1.0 / zoom
    return (
        pymupdf.Rect(
            page.rect.x0 + x * inv_scale,
            page.rect.y0 + y * inv_scale,
            page.rect.x0 + (x + w) * inv_scale,
            page.rect.y0 + (y + h) * inv_scale,
        ),
        provider,
    )


def _auto_trim_page_rect(
    page: pymupdf.Page,
    padding: float,
    use_gpu: bool,
    gpu_info: dict[str, Any],
) -> tuple[pymupdf.Rect, str]:
    """Compute tight content bounding box in visual page.rect coordinates plus padding."""
    prect = page.rect
    page_area = max(1.0, prect.get_area())
    boxes: list[pymupdf.Rect] = []

    for blk in page.get_text("blocks"):
        if len(blk) >= 5 and str(blk[4]).strip():
            r = pymupdf.Rect(blk[:4]) & prect
            if not r.is_empty:
                boxes.append(r)

    for drw in page.get_drawings():
        r = pymupdf.Rect(drw["rect"]) & prect
        if r.is_empty:
            continue
        fill = drw.get("fill")
        stroke = drw.get("color")
        is_full_white_bg = (
            fill is not None
            and all(c >= 0.98 for c in fill[:3])
            and stroke is None
            and (r.get_area() / page_area) >= 0.90
        )
        if not is_full_white_bg:
            boxes.append(r)

    img_rects: list[pymupdf.Rect] = []
    for info in page.get_image_info(xrefs=True):
        r = pymupdf.Rect(info["bbox"]) & prect
        if not r.is_empty:
            img_rects.append(r)
            boxes.append(r)

    provider = "CPU"
    union = pymupdf.EMPTY_RECT()
    for b in boxes:
        union |= b

    # Use pixel bbox fallback for blank vector pages or full-page scanned images
    has_full_scan_img = any((r.get_area() / page_area) >= 0.85 for r in img_rects)
    if union.is_empty or has_full_scan_img or (union.get_area() / page_area) >= 0.96:
        pix_box, provider = _detect_pixel_content_bbox(page, use_gpu, gpu_info)
        if pix_box is not None and not pix_box.is_empty:
            if union.is_empty or has_full_scan_img or pix_box.get_area() < union.get_area():
                union = pix_box

    if union.is_empty:
        return prect, provider

    pad = max(0.0, float(padding))
    padded = pymupdf.Rect(union.x0 - pad, union.y0 - pad, union.x1 + pad, union.y1 + pad) & prect
    if padded.width < 24.0 or padded.height < 24.0:
        return prect, provider
    return padded, provider


def crop_pdf(
    input_path: str,
    output_path: str,
    mode: str = "auto_trim",
    top: float = 0.0,
    right: float = 0.0,
    bottom: float = 0.0,
    left: float = 0.0,
    unit: str = "pt",
    padding: float = 12.0,
    pages: str = "all",
    use_gpu: bool = True,
) -> dict[str, Any]:
    """Crop PDF pages via automatic whitespace trimming or explicit margin insets."""
    mode_clean = (mode or "auto_trim").lower()
    unit_clean = (unit or "pt").lower()
    if mode_clean not in ("auto_trim", "margins"):
        raise ValueError("mode must be 'auto_trim' or 'margins'.")
    if unit_clean not in ("pt", "pct"):
        raise ValueError("unit must be 'pt' or 'pct'.")

    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    gpu_info = gpu_accel.get_gpu_info()
    gpu_provider = "CPU"
    cropped_pages = 0

    doc = _open_unlocked_pdf(input_path)
    try:
        indices = pdf_ops.parse_page_ranges(pages, doc.page_count)
        for idx in indices:
            page = doc[idx]
            prect = page.rect
            if mode_clean == "auto_trim":
                target_vis, prov = _auto_trim_page_rect(page, padding, use_gpu, gpu_info)
                if prov != "CPU":
                    gpu_provider = prov
            else:
                if unit_clean == "pct":
                    m_left = prect.width * (max(0.0, float(left)) / 100.0)
                    m_right = prect.width * (max(0.0, float(right)) / 100.0)
                    m_top = prect.height * (max(0.0, float(top)) / 100.0)
                    m_bottom = prect.height * (max(0.0, float(bottom)) / 100.0)
                else:
                    m_left = max(0.0, float(left))
                    m_right = max(0.0, float(right))
                    m_top = max(0.0, float(top))
                    m_bottom = max(0.0, float(bottom))

                target_vis = pymupdf.Rect(
                    prect.x0 + m_left,
                    prect.y0 + m_top,
                    prect.x1 - m_right,
                    prect.y1 - m_bottom,
                )
                if target_vis.width < 24.0 or target_vis.height < 24.0:
                    raise ValueError(
                        f"Crop margins on page {idx + 1} are too large (remaining area < 24pt)."
                    )

            unrotated = (target_vis * page.derotation_matrix) & page.mediabox
            if not unrotated.is_empty and unrotated.width >= 24.0 and unrotated.height >= 24.0:
                page.set_cropbox(unrotated)
                cropped_pages += 1

        page_count = doc.page_count
        doc.save(output_path, garbage=3, deflate=True, use_objstms=True)
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "cropped_pages": cropped_pages,
        "gpu_provider": gpu_provider,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def _page_has_colored_vectors(page: pymupdf.Page) -> bool:
    """Return True if a page contains non-grayscale vector text or drawings."""
    def _is_colored(rgb: tuple[float, ...] | int | None) -> bool:
        if rgb is None:
            return False
        if isinstance(rgb, int):
            r = (rgb >> 16) & 0xFF
            g = (rgb >> 8) & 0xFF
            b = rgb & 0xFF
            return max(abs(r - g), abs(g - b), abs(r - b)) > 8
        if len(rgb) >= 3:
            return max(abs(rgb[0] - rgb[1]), abs(rgb[1] - rgb[2]), abs(rgb[0] - rgb[2])) > 0.04
        return False

    for drw in page.get_drawings():
        if _is_colored(drw.get("color")) or _is_colored(drw.get("fill")):
            return True
    tdict = page.get_text("dict")
    for blk in tdict.get("blocks", []):
        for line in blk.get("lines", []):
            for span in line.get("spans", []):
                if _is_colored(span.get("color")):
                    return True
    return False


def _transform_page_pixels(
    rgb: np.ndarray,
    operation: str,
    use_gpu: bool,
    gpu_info: dict[str, Any],
) -> tuple[np.ndarray, str]:
    """Apply grayscale, invert, or high-contrast CLAHE via OpenCV OpenCL UMat."""
    use_umat = bool(use_gpu and gpu_info.get("opencl_available"))
    provider = f"OpenCL ({gpu_info['gpu_name']})" if use_umat else "CPU"
    mat: Any = cv2.UMat(rgb) if use_umat else rgb

    if operation == "grayscale":
        out_u = cv2.cvtColor(mat, cv2.COLOR_RGB2GRAY)
    elif operation == "invert":
        out_u = cv2.bitwise_not(mat)
    else:
        # high_contrast: CLAHE on luminance channel for crisp readability
        lab_u = cv2.cvtColor(mat, cv2.COLOR_RGB2LAB)
        lab = lab_u.get() if isinstance(lab_u, cv2.UMat) else lab_u
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        l_eq = clahe.apply(l_ch)
        merged = cv2.merge([l_eq, a_ch, b_ch])
        m_u: Any = cv2.UMat(merged) if use_umat else merged
        out_u = cv2.cvtColor(m_u, cv2.COLOR_LAB2RGB)

    out_np = out_u.get() if isinstance(out_u, cv2.UMat) else out_u
    return out_np, provider


def color_transform_pdf(
    input_path: str,
    output_path: str,
    operation: str = "grayscale",
    method: str = "auto",
    dpi: int = 150,
    quality: int = 85,
    pages: str = "all",
    use_gpu: bool = True,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Transform PDF colors (grayscale, dark-mode invert, or high contrast) using OpenCL GPU."""
    op_clean = (operation or "grayscale").lower()
    meth_clean = (method or "auto").lower()
    if op_clean not in ("grayscale", "invert", "high_contrast"):
        raise ValueError("operation must be 'grayscale', 'invert', or 'high_contrast'.")
    if meth_clean not in ("auto", "raster_gpu", "images_only"):
        raise ValueError("method must be 'auto', 'raster_gpu', or 'images_only'.")

    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    gpu_info = gpu_accel.get_gpu_info()
    gpu_provider = "CPU"
    dpi_val = max(72, min(400, int(dpi)))
    qual_val = max(30, min(100, int(quality)))

    doc = _open_unlocked_pdf(input_path)
    try:
        total_pages = max(1, doc.page_count)
        target_indices = pdf_ops.parse_page_ranges(pages, doc.page_count)
        target_set = set(target_indices)

        use_images_only = False
        if op_clean == "grayscale":
            if meth_clean == "images_only":
                use_images_only = True
            elif meth_clean == "auto":
                has_colored_vec = any(_page_has_colored_vectors(doc[i]) for i in target_indices)
                use_images_only = not has_colored_vec

        if use_images_only:
            if len(target_set) == doc.page_count:
                if use_gpu and gpu_info.get("opencl_available"):
                    cnt = pdf_ops._gpu_downsample_simple_images(
                        doc,
                        dpi_threshold=600,
                        dpi_target=600,
                        quality=qual_val,
                        grayscale=True,
                        progress_cb=progress_cb,
                    )
                    if cnt > 0:
                        gpu_provider = f"OpenCL ({gpu_info['gpu_name']})"
                doc.rewrite_images(
                    dpi_threshold=600,
                    dpi_target=600,
                    quality=qual_val,
                    lossy=True,
                    lossless=True,
                    bitonal=True,
                    color=True,
                    gray=True,
                    set_to_gray=True,
                )
            else:
                seen_xrefs: set[int] = set()
                for idx in target_indices:
                    page = doc[idx]
                    for img_info in page.get_images(full=True):
                        xref = img_info[0]
                        if xref in seen_xrefs:
                            continue
                        seen_xrefs.add(xref)
                        extracted = doc.extract_image(xref)
                        if not extracted or not extracted.get("image"):
                            continue
                        new_bytes = gpu_accel.gpu_resize_jpeg(
                            extracted["image"],
                            target_w=int(extracted.get("width", 100)),
                            target_h=int(extracted.get("height", 100)),
                            quality=qual_val,
                            grayscale=True,
                            use_gpu=use_gpu,
                        )
                        if new_bytes:
                            page.replace_image(xref, stream=new_bytes)
                            if use_gpu and gpu_info.get("opencl_available"):
                                gpu_provider = f"OpenCL ({gpu_info['gpu_name']})"
            page_count = doc.page_count
            doc.save(output_path, garbage=3, deflate=True, use_objstms=True)
            method_used = "images_only"
        else:
            method_used = "raster_gpu"
            zoom = dpi_val / 72.0
            matrix = pymupdf.Matrix(zoom, zoom)
            out_doc = pymupdf.open()
            try:
                for idx in range(doc.page_count):
                    if progress_cb:
                        progress_cb(idx, total_pages, f"Color transforming page {idx + 1} of {total_pages}...")
                    if idx not in target_set:
                        out_doc.insert_pdf(doc, from_page=idx, to_page=idx)
                        continue
                    src_page = doc[idx]
                    pix = src_page.get_pixmap(matrix=matrix, alpha=False)
                    rgb = pdf_ops._pixmap_to_rgb_array(pix)
                    transformed, prov = _transform_page_pixels(rgb, op_clean, use_gpu, gpu_info)
                    if prov != "CPU":
                        gpu_provider = prov

                    if transformed.ndim == 2:
                        ok, buf = cv2.imencode(
                            ".jpg", transformed, [int(cv2.IMWRITE_JPEG_QUALITY), qual_val]
                        )
                    else:
                        bgr = cv2.cvtColor(transformed, cv2.COLOR_RGB2BGR)
                        ok, buf = cv2.imencode(
                            ".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), qual_val]
                        )
                    if not ok:
                        raise RuntimeError(f"Failed to encode transformed page {idx + 1}.")

                    new_page = out_doc.new_page(
                        width=src_page.rect.width, height=src_page.rect.height
                    )
                    new_page.insert_image(new_page.rect, stream=buf.tobytes())

                out_doc.set_metadata(doc.metadata or {})
                try:
                    toc = doc.get_toc(simple=False)
                    if toc:
                        out_doc.set_toc(toc)
                except Exception:
                    pass
                page_count = out_doc.page_count
                out_doc.save(output_path, garbage=3, deflate=True, use_objstms=True)
            finally:
                out_doc.close()

        if progress_cb:
            progress_cb(total_pages, total_pages, "Color transform complete")
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "transformed_pages": len(target_indices),
        "operation": op_clean,
        "method_used": method_used,
        "gpu_provider": gpu_provider,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def repair_pdf(input_path: str, output_path: str) -> dict[str, Any]:
    """Repair and rebuild PDF xref tables and streams cleanly."""
    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    doc = _open_unlocked_pdf(input_path)
    try:
        page_count = doc.page_count
        doc.save(output_path, raise_on_repair=False, **_SAVE_CLEAN_OPTS)
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


_BATCH_OPS = {
    "compress",
    "ocr-pdf",
    "markitdown",
    "flatten",
    "sanitize",
    "crop",
    "grayscale",
    "invert",
    "high_contrast",
    "repair",
}


def batch_process_pdfs(
    input_paths: list[str],
    output_zip_path: str,
    operation: str = "compress",
    params: dict[str, Any] | None = None,
    use_gpu: bool = True,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Run an offline PDF/OCR/MarkItDown operation across multiple files and package a ZIP + report."""
    if not input_paths:
        raise ValueError("Please provide at least one file for batch processing.")
    op_clean = (operation or "compress").lower()
    if op_clean not in _BATCH_OPS:
        raise ValueError(f"Unsupported batch operation '{op_clean}'. Valid: {', '.join(sorted(_BATCH_OPS))}")

    t0 = time.perf_counter()
    cfg = dict(params or {})
    total = len(input_paths)
    total_original = sum(os.path.getsize(p) for p in input_paths)
    succeeded = 0
    failed = 0
    gpu_provider = "CPU"
    items: list[dict[str, Any]] = []
    used_names: set[str] = set()

    def _unique_arcname(stem: str, suffix: str) -> str:
        candidate = f"{stem}{suffix}"
        counter = 1
        while candidate in used_names:
            candidate = f"{stem}_{counter}{suffix}"
            counter += 1
        used_names.add(candidate)
        return candidate

    with tempfile.TemporaryDirectory(prefix="localpdf_batch_") as tmp_dir:
        with zipfile.ZipFile(output_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, in_path in enumerate(input_paths, start=1):
                fname = Path(in_path).name
                stem = Path(in_path).stem
                if progress_cb:
                    progress_cb(idx - 1, total, f"[{idx}/{total}] Processing {fname} ({op_clean})...")
                item_t0 = time.perf_counter()
                orig_sz = os.path.getsize(in_path)
                out_ext = ".md" if op_clean == "markitdown" else ".pdf"
                out_file = os.path.join(tmp_dir, f"item_{idx}{out_ext}")

                try:
                    if op_clean == "compress":
                        stats = pdf_ops.compress_pdf(
                            in_path,
                            out_file,
                            level=str(cfg.get("level") or "medium"),
                            dpi=cfg.get("dpi") or None,
                            quality=cfg.get("quality") or None,
                            grayscale=bool(cfg.get("grayscale", False)),
                            subset_fonts=bool(cfg.get("subset_fonts", True)),
                            use_gpu=use_gpu,
                        )
                    elif op_clean == "ocr-pdf":
                        stats = pdf_ops.ocr_pdf(
                            in_path,
                            out_file,
                            dpi=int(cfg.get("dpi") or 200),
                            mode=str(cfg.get("mode") or "skip_existing"),
                            use_gpu=use_gpu,
                        )
                    elif op_clean == "markitdown":
                        stats = pdf_ops.convert_to_markdown(
                            in_path,
                            out_file,
                            engine=str(cfg.get("engine") or "auto"),
                            dpi=int(cfg.get("dpi") or 200),
                            use_gpu=use_gpu,
                        )
                    elif op_clean == "flatten":
                        stats = flatten_pdf(
                            in_path,
                            out_file,
                            flatten_forms=bool(cfg.get("flatten_forms", True)),
                            flatten_annots=bool(cfg.get("flatten_annots", True)),
                            rasterize=bool(cfg.get("rasterize", False)),
                            dpi=int(cfg.get("dpi") or 150),
                        )
                    elif op_clean == "sanitize":
                        stats = sanitize_pdf(
                            in_path,
                            out_file,
                            mode=str(cfg.get("mode") or "strip_all"),
                            strip_metadata=bool(cfg.get("strip_metadata", True)),
                            strip_xmp=bool(cfg.get("strip_xmp", True)),
                            strip_js=bool(cfg.get("strip_js", True)),
                            strip_embedded=bool(cfg.get("strip_embedded", True)),
                            strip_annotations=bool(cfg.get("strip_annotations", False)),
                            strip_links=bool(cfg.get("strip_links", False)),
                            strip_hidden_text=bool(cfg.get("strip_hidden_text", False)),
                        )
                    elif op_clean == "crop":
                        stats = crop_pdf(
                            in_path,
                            out_file,
                            mode=str(cfg.get("mode") or "auto_trim"),
                            top=float(cfg.get("top") or 0.0),
                            right=float(cfg.get("right") or 0.0),
                            bottom=float(cfg.get("bottom") or 0.0),
                            left=float(cfg.get("left") or 0.0),
                            unit=str(cfg.get("unit") or "pt"),
                            padding=float(cfg.get("padding") or 12.0),
                            pages=str(cfg.get("pages") or "all"),
                            use_gpu=use_gpu,
                        )
                    elif op_clean in ("grayscale", "invert", "high_contrast"):
                        stats = color_transform_pdf(
                            in_path,
                            out_file,
                            operation=op_clean,
                            method=str(cfg.get("method") or "auto"),
                            dpi=int(cfg.get("dpi") or 150),
                            quality=int(cfg.get("quality") or 85),
                            pages=str(cfg.get("pages") or "all"),
                            use_gpu=use_gpu,
                        )
                    else:
                        stats = repair_pdf(in_path, out_file)

                    arcname = _unique_arcname(stem, f"_{op_clean}{out_ext}" if out_ext == ".pdf" else ".md")
                    zf.write(out_file, arcname=arcname)
                    succeeded += 1
                    prov = str(stats.get("gpu_provider", ""))
                    if prov and prov != "CPU" and not prov.startswith("N/A"):
                        gpu_provider = prov
                    items.append(
                        {
                            "filename": fname,
                            "output_name": arcname,
                            "status": "ok",
                            "original_size": orig_sz,
                            "output_size": stats.get("output_size", os.path.getsize(out_file)),
                            "page_count": stats.get("page_count", 0),
                            "elapsed_ms": int((time.perf_counter() - item_t0) * 1000),
                        }
                    )
                except Exception as exc:
                    failed += 1
                    items.append(
                        {
                            "filename": fname,
                            "output_name": None,
                            "status": "error",
                            "original_size": orig_sz,
                            "output_size": 0,
                            "error": str(exc),
                            "elapsed_ms": int((time.perf_counter() - item_t0) * 1000),
                        }
                    )

                if progress_cb:
                    progress_cb(idx, total, f"[{idx}/{total}] Finished {fname}")

            report = {
                "operation": op_clean,
                "total": total,
                "succeeded": succeeded,
                "failed": failed,
                "gpu_provider": gpu_provider,
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
                "items": items,
            }
            zf.writestr("batch_report.json", json.dumps(report, indent=2))

    return {
        "original_size": total_original,
        "output_size": os.path.getsize(output_zip_path),
        "page_count": total,
        "batch_total": total,
        "batch_succeeded": succeeded,
        "batch_failed": failed,
        "operation": op_clean,
        "gpu_provider": gpu_provider,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "report": report,
    }
