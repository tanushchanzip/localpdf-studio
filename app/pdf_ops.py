"""Offline PDF processing operations powered by PyMuPDF, Pillow, GPU ONNX Runtime, and Microsoft MarkItDown."""

from __future__ import annotations

import json
import os
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pymupdf
from PIL import Image

from app import gpu_accel

_TIKTOKEN_LOCK = threading.Lock()
_TIKTOKEN_ENCODINGS: dict[str, Any] = {}
_TIKTOKEN_CACHE_DIR = str(Path(__file__).resolve().parent / "tiktoken_cache")


def count_text_metrics(text: str) -> dict[str, int]:
    """Compute BPE token counts (o200k_base & cl100k_base), words, and characters."""
    if not text:
        return {"token_count": 0, "token_count_cl100k": 0, "word_count": 0, "char_count": 0}

    word_count = len(text.split())
    char_count = len(text)
    tok_o200k = 0
    tok_cl100k = 0

    try:
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", _TIKTOKEN_CACHE_DIR)
        import tiktoken

        with _TIKTOKEN_LOCK:
            for enc_name in ("o200k_base", "cl100k_base"):
                if enc_name not in _TIKTOKEN_ENCODINGS:
                    _TIKTOKEN_ENCODINGS[enc_name] = tiktoken.get_encoding(enc_name)

        tok_o200k = len(_TIKTOKEN_ENCODINGS["o200k_base"].encode(text, disallowed_special=()))
        tok_cl100k = len(_TIKTOKEN_ENCODINGS["cl100k_base"].encode(text, disallowed_special=()))
    except Exception:
        approx = max(1, (char_count + 3) // 4)
        tok_o200k = approx
        tok_cl100k = approx

    return {
        "token_count": tok_o200k,
        "token_count_cl100k": tok_cl100k,
        "word_count": word_count,
        "char_count": char_count,
    }


COMPRESSION_PRESETS: dict[str, dict[str, Any]] = {
    "extreme": {
        "dpi_threshold": 90,
        "dpi_target": 72,
        "quality": 40,
        "lossy": True,
        "lossless": True,
        "bitonal": True,
        "color": True,
        "gray": True,
    },
    "high": {
        "dpi_threshold": 120,
        "dpi_target": 96,
        "quality": 55,
        "lossy": True,
        "lossless": True,
        "bitonal": True,
        "color": True,
        "gray": True,
    },
    "medium": {
        "dpi_threshold": 180,
        "dpi_target": 144,
        "quality": 70,
        "lossy": True,
        "lossless": True,
        "bitonal": True,
        "color": True,
        "gray": True,
    },
    "low": {
        "dpi_threshold": 250,
        "dpi_target": 200,
        "quality": 85,
        "lossy": True,
        "lossless": True,
        "bitonal": True,
        "color": True,
        "gray": True,
    },
}

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def parse_page_ranges(spec: str, total_pages: int) -> list[int]:
    """Parse 1-based page range string like '1-3, 5, 7-end' into sorted 0-based indices."""
    spec = spec.strip()
    if not spec or spec.lower() == "all":
        return list(range(total_pages))

    indices: list[int] = []
    seen: set[int] = set()
    for raw_part in spec.split(","):
        part = raw_part.strip().lower()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start = 1 if not start_s.strip() else int(start_s.strip())
            end = total_pages if end_s.strip() in ("", "end") else int(end_s.strip())
            if start > end:
                start, end = end, start
            for p in range(max(1, start), min(total_pages, end) + 1):
                idx = p - 1
                if idx not in seen:
                    seen.add(idx)
                    indices.append(idx)
        else:
            p = total_pages if part == "end" else int(part)
            if 1 <= p <= total_pages:
                idx = p - 1
                if idx not in seen:
                    seen.add(idx)
                    indices.append(idx)
    return indices


def _hex_to_rgb_float(hex_color: str) -> tuple[float, float, float]:
    """Convert '#RRGGBB' to (r, g, b) floats in 0..1."""
    c = hex_color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0.5, 0.5, 0.5)
    return (
        int(c[0:2], 16) / 255.0,
        int(c[2:4], 16) / 255.0,
        int(c[4:6], 16) / 255.0,
    )


def inspect_pdf(input_path: str) -> dict[str, Any]:
    """Return metadata and page count for a PDF."""
    try:
        doc = pymupdf.open(input_path)
    except Exception as exc:
        raise ValueError(f"Could not open PDF: {exc}") from exc

    needs_password = doc.needs_pass
    page_count = 0 if needs_password else doc.page_count
    file_size = os.path.getsize(input_path)
    doc.close()
    return {
        "page_count": page_count,
        "file_size": file_size,
        "needs_password": needs_password,
    }


def render_thumbnail(input_path: str, page_num: int, max_width: int = 240) -> bytes:
    """Render a 1-based page number to PNG bytes for preview."""
    doc = pymupdf.open(input_path)
    try:
        if page_num < 1 or page_num > doc.page_count:
            raise ValueError(f"Page {page_num} out of range (1..{doc.page_count})")
        page = doc[page_num - 1]
        zoom = max(0.2, min(2.0, max_width / max(page.rect.width, 1.0)))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def _gpu_downsample_simple_images(
    doc: pymupdf.Document,
    dpi_threshold: int,
    dpi_target: int,
    quality: int,
    grayscale: bool,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> int:
    """Downsample opaque RGB/Gray images on GPU OpenCL and return count of replaced images."""
    replaced = 0
    seen_xrefs: set[int] = set()
    total_pages = max(1, doc.page_count)

    for page_idx, page in enumerate(doc, start=1):
        if progress_cb:
            progress_cb(page_idx - 1, total_pages, f"Compressing images on page {page_idx} of {total_pages}...")
        for img_info in page.get_images(full=True):
            xref, smask, orig_w, orig_h, bpc, colorspace = img_info[:6]
            if xref in seen_xrefs or smask != 0 or bpc != 8:
                continue
            if colorspace not in ("DeviceRGB", "DeviceGray", "ICCBased"):
                continue
            seen_xrefs.add(xref)

            rects = page.get_image_rects(xref)
            if not rects:
                continue

            max_w_pt = max(r.width for r in rects)
            max_h_pt = max(r.height for r in rects)
            if max_w_pt <= 1 or max_h_pt <= 1:
                continue

            cur_dpi_x = orig_w * 72.0 / max_w_pt
            cur_dpi_y = orig_h * 72.0 / max_h_pt
            cur_dpi = max(cur_dpi_x, cur_dpi_y)

            if cur_dpi <= dpi_threshold and not grayscale:
                continue

            scale = min(1.0, dpi_target / max(cur_dpi, 1.0))
            target_w = max(16, int(round(orig_w * scale)))
            target_h = max(16, int(round(orig_h * scale)))

            extracted = doc.extract_image(xref)
            if not extracted or not extracted.get("image"):
                continue
            if extracted.get("colorspace") not in (1, 3):
                continue
            raw_bytes = extracted["image"]

            new_bytes = gpu_accel.gpu_resize_jpeg(
                raw_bytes,
                target_w=target_w,
                target_h=target_h,
                quality=quality,
                grayscale=grayscale,
                use_gpu=True,
            )
            if new_bytes and len(new_bytes) < len(raw_bytes):
                page.replace_image(xref, stream=new_bytes)
                replaced += 1

    return replaced


def compress_pdf(
    input_path: str,
    output_path: str,
    level: str = "medium",
    dpi: int | None = None,
    quality: int | None = None,
    grayscale: bool = False,
    subset_fonts: bool = True,
    use_gpu: bool = True,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Compress a PDF using OpenCL GPU image downsampling + PyMuPDF optimization."""
    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    gpu_info = gpu_accel.get_gpu_info()
    used_gpu_provider = "CPU"

    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first before compressing.")

        page_count = doc.page_count
        if progress_cb:
            progress_cb(0, max(1, page_count), "Analyzing PDF images...")

        if level != "lossless":
            if level == "custom":
                target_dpi = max(36, min(600, int(dpi or 144)))
                target_quality = max(10, min(100, int(quality or 70)))
                dpi_thresh = int(target_dpi * 1.25)
            else:
                preset = COMPRESSION_PRESETS.get(level, COMPRESSION_PRESETS["medium"])
                target_dpi = preset["dpi_target"]
                target_quality = preset["quality"]
                dpi_thresh = preset["dpi_threshold"]

            if use_gpu and gpu_info["opencl_available"]:
                gpu_count = _gpu_downsample_simple_images(
                    doc,
                    dpi_threshold=dpi_thresh,
                    dpi_target=target_dpi,
                    quality=target_quality,
                    grayscale=grayscale,
                    progress_cb=progress_cb,
                )
                if gpu_count > 0:
                    used_gpu_provider = f"OpenCL ({gpu_info['gpu_name']})"

            if progress_cb:
                progress_cb(page_count, max(1, page_count), "Optimizing remaining images & streams...")
            doc.rewrite_images(
                dpi_threshold=dpi_thresh,
                dpi_target=target_dpi,
                quality=target_quality,
                lossy=True,
                lossless=True,
                bitonal=True,
                color=True,
                gray=True,
                set_to_gray=grayscale,
            )

        if subset_fonts:
            try:
                doc.subset_fonts()
            except Exception:
                pass

        doc.save(
            output_path,
            garbage=4,
            deflate=True,
            deflate_images=True,
            deflate_fonts=True,
            clean=True,
            use_objstms=True,
        )
    finally:
        doc.close()

    output_size = os.path.getsize(output_path)
    return {
        "original_size": original_size,
        "output_size": output_size,
        "page_count": page_count,
        "gpu_provider": used_gpu_provider,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def merge_pdfs(input_paths: list[str], output_path: str) -> dict[str, Any]:
    """Merge multiple PDFs in order into a single PDF."""
    if len(input_paths) < 2:
        raise ValueError("Please provide at least 2 PDF files to merge.")

    original_size = sum(os.path.getsize(p) for p in input_paths)
    merged = pymupdf.open()
    try:
        for path in input_paths:
            src = pymupdf.open(path)
            try:
                if src.needs_pass:
                    raise ValueError(f"File '{Path(path).name}' is password-protected.")
                merged.insert_pdf(src)
            finally:
                src.close()
        page_count = merged.page_count
        merged.save(output_path, garbage=3, deflate=True, use_objstms=True)
    finally:
        merged.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
    }


def split_pdf(
    input_path: str,
    output_dir: str,
    mode: str = "ranges",
    ranges: str = "1-end",
    every_n: int = 1,
    merge_ranges: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Split a PDF by page ranges, every N pages, or all individual pages."""
    original_size = os.path.getsize(input_path)
    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")
        total = doc.page_count

        if mode == "ranges" and merge_ranges:
            indices = parse_page_ranges(ranges, total)
            if not indices:
                raise ValueError("No valid pages matched the specified range.")
            out_pdf = os.path.join(output_dir, "split.pdf")
            new_doc = pymupdf.open()
            for idx in indices:
                new_doc.insert_pdf(doc, from_page=idx, to_page=idx)
            new_doc.save(out_pdf, garbage=3, deflate=True)
            new_doc.close()
            return out_pdf, {
                "original_size": original_size,
                "output_size": os.path.getsize(out_pdf),
                "page_count": len(indices),
                "is_zip": False,
            }

        zip_path = os.path.join(output_dir, "split_pages.zip")
        parts: list[tuple[str, list[int]]] = []

        if mode == "all":
            for i in range(total):
                parts.append((f"page_{i + 1:04d}.pdf", [i]))
        elif mode == "every_n":
            step = max(1, int(every_n))
            for idx, start in enumerate(range(0, total, step), start=1):
                end = min(total, start + step)
                parts.append((f"part_{idx:03d}_pages_{start + 1}-{end}.pdf", list(range(start, end))))
        else:
            for idx, raw_part in enumerate(ranges.split(","), start=1):
                idxs = parse_page_ranges(raw_part, total)
                if idxs:
                    parts.append((f"range_{idx:03d}.pdf", idxs))

        if not parts:
            raise ValueError("No pages selected to split.")

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for filename, idxs in parts:
                part_doc = pymupdf.open()
                for i in idxs:
                    part_doc.insert_pdf(doc, from_page=i, to_page=i)
                part_bytes = part_doc.tobytes(garbage=3, deflate=True)
                part_doc.close()
                zf.writestr(filename, part_bytes)

        return zip_path, {
            "original_size": original_size,
            "output_size": os.path.getsize(zip_path),
            "page_count": total,
            "is_zip": True,
        }
    finally:
        doc.close()


def organize_pdf(input_path: str, output_path: str, pages_json: str) -> dict[str, Any]:
    """Reorder, remove, and rotate pages based on JSON list of {page: int, rotate: int}."""
    original_size = os.path.getsize(input_path)
    items = json.loads(pages_json)
    if not items:
        raise ValueError("At least one page must remain in the output PDF.")

    src = pymupdf.open(input_path)
    out = pymupdf.open()
    try:
        if src.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")
        for item in items:
            p_num = int(item["page"])
            rot = int(item.get("rotate", 0)) % 360
            if p_num < 1 or p_num > src.page_count:
                continue
            out.insert_pdf(src, from_page=p_num - 1, to_page=p_num - 1)
            if rot:
                page = out[-1]
                page.set_rotation((page.rotation + rot) % 360)

        if out.page_count == 0:
            raise ValueError("No valid pages selected.")

        out.save(output_path, garbage=3, deflate=True, use_objstms=True)
        page_count = out.page_count
    finally:
        out.close()
        src.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
    }


def rotate_pdf(
    input_path: str,
    output_path: str,
    angle: int = 90,
    pages: str = "all",
) -> dict[str, Any]:
    """Rotate all or selected pages by 90, 180, or 270 degrees."""
    original_size = os.path.getsize(input_path)
    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")
        indices = parse_page_ranges(pages, doc.page_count)
        for idx in indices:
            page = doc[idx]
            page.set_rotation((page.rotation + angle) % 360)
        doc.save(output_path, garbage=3, deflate=True)
        page_count = doc.page_count
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
    }


def pdf_to_images(
    input_path: str,
    output_dir: str,
    fmt: str = "jpg",
    dpi: int = 150,
    pages: str = "all",
) -> tuple[str, dict[str, Any]]:
    """Render PDF pages to PNG or JPG images (single file or ZIP)."""
    original_size = os.path.getsize(input_path)
    fmt_clean = "png" if fmt.lower() == "png" else "jpg"
    dpi_val = max(36, min(600, int(dpi)))
    zoom = dpi_val / 72.0
    matrix = pymupdf.Matrix(zoom, zoom)

    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")
        indices = parse_page_ranges(pages, doc.page_count)
        if not indices:
            raise ValueError("No valid pages selected.")

        if len(indices) == 1:
            idx = indices[0]
            pix = doc[idx].get_pixmap(matrix=matrix, alpha=False)
            out_img = os.path.join(output_dir, f"page_{idx + 1}.{fmt_clean}")
            if fmt_clean == "png":
                pix.save(out_img)
            else:
                pix.save(out_img, jpg_quality=90)
            return out_img, {
                "original_size": original_size,
                "output_size": os.path.getsize(out_img),
                "page_count": 1,
                "is_zip": False,
                "ext": fmt_clean,
            }

        zip_path = os.path.join(output_dir, f"pdf_images_{fmt_clean}.zip")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx in indices:
                pix = doc[idx].get_pixmap(matrix=matrix, alpha=False)
                if fmt_clean == "png":
                    img_bytes = pix.tobytes("png")
                else:
                    img_bytes = pix.tobytes("jpeg", jpg_quality=90)
                zf.writestr(f"page_{idx + 1:04d}.{fmt_clean}", img_bytes)

        return zip_path, {
            "original_size": original_size,
            "output_size": os.path.getsize(zip_path),
            "page_count": len(indices),
            "is_zip": True,
            "ext": "zip",
        }
    finally:
        doc.close()


def images_to_pdf(
    input_paths: list[str],
    output_path: str,
    page_size: str = "fit",
    margin: int = 0,
    use_gpu: bool = True,
) -> dict[str, Any]:
    """Convert multiple images into a single PDF using OpenCL GPU preprocessing when available."""
    if not input_paths:
        raise ValueError("Please provide at least one image.")

    t0 = time.perf_counter()
    original_size = sum(os.path.getsize(p) for p in input_paths)
    gpu_info = gpu_accel.get_gpu_info()
    used_gpu = "OpenCL" if (use_gpu and gpu_info["opencl_available"]) else "CPU"

    doc = pymupdf.open()
    try:
        for img_path in input_paths:
            with Image.open(img_path) as im:
                w, h = im.size
                raw_rgb = im.convert("RGB") if im.mode in ("RGBA", "P", "LA") else im
                tmp_jpg = f"{img_path}.converted.jpg"
                if use_gpu and gpu_info["opencl_available"]:
                    raw_bytes = Path(img_path).read_bytes()
                    gpu_jpg = gpu_accel.gpu_resize_jpeg(
                        raw_bytes,
                        target_w=w,
                        target_h=h,
                        quality=92,
                        grayscale=False,
                        use_gpu=True,
                    )
                    if gpu_jpg:
                        Path(tmp_jpg).write_bytes(gpu_jpg)
                    else:
                        raw_rgb.save(tmp_jpg, format="JPEG", quality=92)
                else:
                    raw_rgb.save(tmp_jpg, format="JPEG", quality=92)

            if page_size.lower() == "a4":
                pw, ph = (595, 842) if h >= w else (842, 595)
            elif page_size.lower() == "letter":
                pw, ph = (612, 792) if h >= w else (792, 612)
            else:
                pw, ph = float(w), float(h)

            page = doc.new_page(width=pw, height=ph)
            m = max(0, int(margin))
            rect = pymupdf.Rect(m, m, max(m + 10, pw - m), max(m + 10, ph - m))
            page.insert_image(rect, filename=tmp_jpg, keep_proportion=True)

        doc.save(output_path, garbage=3, deflate=True)
        page_count = doc.page_count
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "gpu_provider": used_gpu,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def protect_pdf(
    input_path: str,
    output_path: str,
    user_password: str,
    owner_password: str = "",
) -> dict[str, Any]:
    """Encrypt a PDF with AES-256."""
    if not user_password:
        raise ValueError("Password cannot be empty.")
    original_size = os.path.getsize(input_path)
    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is already password-protected.")
        page_count = doc.page_count
        perm = (
            pymupdf.PDF_PERM_ACCESSIBILITY
            | pymupdf.PDF_PERM_PRINT
            | pymupdf.PDF_PERM_COPY
            | pymupdf.PDF_PERM_ANNOTATE
        )
        doc.save(
            output_path,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw=user_password,
            owner_pw=owner_password or user_password,
            permissions=perm,
        )
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
    }


def unlock_pdf(input_path: str, output_path: str, password: str) -> dict[str, Any]:
    """Remove password protection from a PDF given its password."""
    original_size = os.path.getsize(input_path)
    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            if not doc.authenticate(password):
                raise ValueError("Incorrect password.")
        page_count = doc.page_count
        doc.save(output_path, encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=3, deflate=True)
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
    }


def watermark_pdf(
    input_path: str,
    output_path: str,
    text: str,
    opacity: float = 0.25,
    angle: int = 45,
    font_size: int = 48,
    color: str = "#888888",
    position: str = "center",
) -> dict[str, Any]:
    """Stamp a text watermark onto every page of a PDF."""
    if not text.strip():
        raise ValueError("Watermark text cannot be empty.")

    original_size = os.path.getsize(input_path)
    rgb = _hex_to_rgb_float(color)
    alpha = max(0.05, min(1.0, float(opacity)))
    fsize = max(8, min(180, int(font_size)))

    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")

        for page in doc:
            rect = page.rect
            if position == "top":
                box = pymupdf.Rect(0, 20, rect.width, rect.height * 0.25)
                rot = 0
            elif position == "bottom":
                box = pymupdf.Rect(0, rect.height * 0.75, rect.width, rect.height - 20)
                rot = 0
            else:
                box = rect
                rot = angle

            if rot in (0, 90, 180, 270):
                page.insert_textbox(
                    box,
                    text,
                    fontsize=fsize,
                    fontname="helv",
                    color=rgb,
                    fill_opacity=alpha,
                    align=pymupdf.TEXT_ALIGN_CENTER,
                    rotate=rot,
                )
            else:
                cx, cy = rect.width / 2.0, rect.height / 2.0
                tw = pymupdf.get_text_length(text, fontname="helv", fontsize=fsize)
                pt = pymupdf.Point(cx - tw / 2.0, cy + fsize / 3.0)
                morph = (pymupdf.Point(cx, cy), pymupdf.Matrix(-rot))
                page.insert_text(
                    pt,
                    text,
                    fontsize=fsize,
                    fontname="helv",
                    color=rgb,
                    fill_opacity=alpha,
                    morph=morph,
                )

        page_count = doc.page_count
        doc.save(output_path, garbage=3, deflate=True)
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
    }


def add_page_numbers(
    input_path: str,
    output_path: str,
    position: str = "bottom-center",
    start_num: int = 1,
    fmt: str = "{n} / {total}",
    font_size: int = 11,
) -> dict[str, Any]:
    """Add page numbers to every page of a PDF."""
    original_size = os.path.getsize(input_path)
    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")

        total = doc.page_count
        fsize = max(6, min(48, int(font_size)))
        margin = 24

        for idx, page in enumerate(doc):
            num = start_num + idx
            label = fmt.replace("{n}", str(num)).replace("{total}", str(total + start_num - 1))
            rect = page.rect

            if "left" in position:
                align = pymupdf.TEXT_ALIGN_LEFT
            elif "right" in position:
                align = pymupdf.TEXT_ALIGN_RIGHT
            else:
                align = pymupdf.TEXT_ALIGN_CENTER

            if position.startswith("top"):
                box = pymupdf.Rect(margin, 14, rect.width - margin, 14 + fsize * 2)
            else:
                box = pymupdf.Rect(margin, rect.height - margin - fsize, rect.width - margin, rect.height - 8)

            page.insert_textbox(
                box,
                label,
                fontsize=fsize,
                fontname="helv",
                color=(0.2, 0.2, 0.2),
                align=align,
            )

        doc.save(output_path, garbage=3, deflate=True)
        page_count = doc.page_count
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
    }


def extract_text(input_path: str, output_path: str, fmt: str = "txt") -> dict[str, Any]:
    """Extract text from all pages of a PDF to .txt or .md."""
    original_size = os.path.getsize(input_path)
    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")
        chunks: list[str] = []
        for idx, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if fmt == "md":
                chunks.append(f"## Page {idx}\n\n{text}\n")
            else:
                chunks.append(f"--- Page {idx} ---\n{text}\n")
        page_count = doc.page_count
    finally:
        doc.close()

    out_text = "\n".join(chunks)
    Path(output_path).write_text(out_text, encoding="utf-8")
    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        **count_text_metrics(out_text),
    }


def _pixmap_to_rgb_array(pix: pymupdf.Pixmap) -> np.ndarray:
    """Convert a PyMuPDF RGB Pixmap to an HxWx3 numpy uint8 array."""
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()


def _format_ocr_results_as_markdown(ocr_res: list[Any] | None) -> str:
    """Group RapidOCR box detections into ordered lines and Markdown paragraphs/headings."""
    if not ocr_res:
        return ""

    items: list[dict[str, Any]] = []
    for box, text, score in ocr_res:
        clean = (text or "").strip()
        if not clean:
            continue
        xs = [pt[0] for pt in box]
        ys = [pt[1] for pt in box]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        items.append(
            {
                "text": clean,
                "x0": min_x,
                "x1": max_x,
                "y0": min_y,
                "y1": max_y,
                "yc": (min_y + max_y) / 2.0,
                "h": max(1.0, max_y - min_y),
            }
        )

    if not items:
        return ""

    items.sort(key=lambda it: (it["yc"], it["x0"]))
    heights = sorted(it["h"] for it in items)
    median_h = heights[len(heights) // 2]

    lines: list[list[dict[str, Any]]] = []
    for item in items:
        if not lines:
            lines.append([item])
            continue
        last_line = lines[-1]
        avg_yc = sum(x["yc"] for x in last_line) / len(last_line)
        avg_h = sum(x["h"] for x in last_line) / len(last_line)
        if abs(item["yc"] - avg_yc) <= max(avg_h, item["h"]) * 0.55:
            last_line.append(item)
        else:
            lines.append([item])

    md_lines: list[str] = []
    prev_y1: float | None = None
    for line in lines:
        line.sort(key=lambda x: x["x0"])
        joined = " ".join(x["text"] for x in line)
        line_h = sum(x["h"] for x in line) / len(line)
        line_y0 = min(x["y0"] for x in line)
        line_y1 = max(x["y1"] for x in line)

        if prev_y1 is not None and (line_y0 - prev_y1) > median_h * 0.9:
            md_lines.append("")

        if line_h >= median_h * 1.45 and len(joined) <= 90:
            md_lines.append(f"### {joined}")
        else:
            md_lines.append(joined)
        prev_y1 = line_y1

    return "\n".join(md_lines).strip()


def ocr_pdf(
    input_path: str,
    output_path: str,
    dpi: int = 200,
    mode: str = "skip_existing",
    use_gpu: bool = True,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Run GPU-accelerated RapidOCR and embed an invisible searchable text layer into the PDF."""
    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    dpi_val = max(100, min(400, int(dpi)))
    zoom = dpi_val / 72.0
    matrix = pymupdf.Matrix(zoom, zoom)

    if progress_cb:
        progress_cb(0, 1, "Loading OCR model on GPU..." if use_gpu else "Loading OCR model on CPU...")
    ocr_engine, provider = gpu_accel.get_ocr_engine(use_gpu=use_gpu)
    font = pymupdf.Font("cjk")

    doc = pymupdf.open(input_path)
    ocr_pages = 0
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")

        total_pages = max(1, doc.page_count)
        for idx, page in enumerate(doc, start=1):
            existing_text = page.get_text("text").strip()
            if mode == "skip_existing" and len(existing_text) >= 30:
                if progress_cb:
                    progress_cb(idx, total_pages, f"Page {idx} of {total_pages}: Skipped (already searchable)")
                continue

            if progress_cb:
                progress_cb(idx - 1, total_pages, f"Running OCR on page {idx} of {total_pages}...")
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img_np = _pixmap_to_rgb_array(pix)
            results, _ = ocr_engine(img_np)
            if not results:
                if progress_cb:
                    progress_cb(idx, total_pages, f"Completed page {idx} of {total_pages} (no text)")
                continue

            ocr_pages += 1
            page.insert_font(fontname="ocrcjk", fontbuffer=font.buffer)
            rect_matrix = pymupdf.Rect(pix.irect).torect(page.rect)

            for box, text, _score in results:
                clean = (text or "").strip()
                if not clean:
                    continue
                rect = (
                    pymupdf.Rect(
                        min(p[0] for p in box),
                        min(p[1] for p in box),
                        max(p[0] for p in box),
                        max(p[1] for p in box),
                    )
                    * rect_matrix
                )
                if rect.width <= 1 or rect.height <= 1:
                    continue
                fontsize = max(4.0, rect.height * 0.78)
                tl = font.text_length(clean, fontsize)
                if tl > rect.width * 1.02 and tl > 0:
                    fontsize = max(4.0, fontsize * (rect.width / tl))
                page.insert_text(
                    rect.bl + (0, -0.18 * rect.height),
                    clean,
                    fontsize=fontsize,
                    fontname="ocrcjk",
                    render_mode=3,
                )

            if progress_cb:
                progress_cb(idx, total_pages, f"OCR completed page {idx} of {total_pages}")

        page_count = doc.page_count
        if progress_cb:
            progress_cb(total_pages, total_pages, "Saving searchable PDF...")
        doc.save(output_path, garbage=3, deflate=True, use_objstms=True)
    finally:
        doc.close()

    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "ocr_pages": ocr_pages,
        "gpu_provider": provider,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def convert_to_markdown(
    input_path: str,
    output_path: str,
    engine: str = "auto",
    dpi: int = 200,
    use_gpu: bool = True,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Convert PDFs, images, or Office/web files to Markdown using Microsoft MarkItDown and GPU OCR."""
    from markitdown import MarkItDown

    t0 = time.perf_counter()
    original_size = os.path.getsize(input_path)
    ext = Path(input_path).suffix.lower()
    dpi_val = max(100, min(400, int(dpi)))
    ocr_pages = 0
    page_count = 1
    gpu_provider = "CPU"
    engine_used = engine

    # 1. Image input -> GPU RapidOCR to Markdown
    if ext in IMAGE_EXTENSIONS:
        if progress_cb:
            progress_cb(0, 1, "Running OCR on image...")
        ocr_engine, gpu_provider = gpu_accel.get_ocr_engine(use_gpu=use_gpu)
        with Image.open(input_path) as im:
            img_np = np.array(im.convert("RGB"))
        results, _ = ocr_engine(img_np)
        md_text = _format_ocr_results_as_markdown(results)
        ocr_pages = 1
        engine_used = "RapidOCR (Image -> Markdown)"
        Path(output_path).write_text(md_text, encoding="utf-8")
        if progress_cb:
            progress_cb(1, 1, "Markdown ready")
        return {
            "original_size": original_size,
            "output_size": os.path.getsize(output_path),
            "page_count": 1,
            "ocr_pages": ocr_pages,
            "gpu_provider": gpu_provider,
            "engine_used": engine_used,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            **count_text_metrics(md_text),
        }

    # 2. Non-PDF Office/HTML/Text inputs -> Microsoft MarkItDown
    if ext != ".pdf":
        if progress_cb:
            progress_cb(0, 1, "Converting with Microsoft MarkItDown...")
        md_converter = MarkItDown()
        res = md_converter.convert(input_path)
        md_text = (res.markdown or "").strip()
        engine_used = "Microsoft MarkItDown"
        Path(output_path).write_text(md_text, encoding="utf-8")
        if progress_cb:
            progress_cb(1, 1, "Markdown ready")
        return {
            "original_size": original_size,
            "output_size": os.path.getsize(output_path),
            "page_count": 1,
            "ocr_pages": 0,
            "gpu_provider": "N/A (Native Text)",
            "engine_used": engine_used,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            **count_text_metrics(md_text),
        }

    # 3. PDF input
    if progress_cb:
        progress_cb(0, 1, "Inspecting PDF pages...")
    doc = pymupdf.open(input_path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected. Unlock it first.")
        page_count = doc.page_count
        native_pages = [i for i in range(page_count) if len(doc[i].get_text("text").strip()) >= 25]
        scanned_pages = [i for i in range(page_count) if i not in native_pages]
    finally:
        doc.close()

    total_p = max(1, page_count)

    if engine == "markitdown":
        if progress_cb:
            progress_cb(0, total_p, "Running Microsoft MarkItDown...")
        md_converter = MarkItDown()
        res = md_converter.convert(input_path)
        md_text = (res.markdown or "").strip()
        engine_used = "Microsoft MarkItDown"
        gpu_provider = "CPU only (MarkItDown text parser)"
    elif engine == "pymupdf_gpu":
        import pymupdf4llm
        from pymupdf4llm.ocr.exec_ocr_interface import exec_ocr_full

        if progress_cb:
            progress_cb(0, total_p, "Loading CUDA Layout & OCR models...")
        layout_gpu = gpu_accel.activate_layout_model(use_gpu=use_gpu)
        ocr_engine, ocr_provider = gpu_accel.get_ocr_engine(use_gpu=use_gpu)

        def _gpu_full_ocr(img: np.ndarray) -> list[tuple[Any, str, float]]:
            nonlocal ocr_pages
            res_list, _ = ocr_engine(img)
            if res_list:
                ocr_pages += 1
                return [(b, t, float(s)) for b, t, s in res_list]
            return []

        def _gpu_ocr_cb(page: Any, dpi: int = dpi_val, pixmap: Any = None, language: Any = None, keep_ocr_text: bool = False) -> Any:
            p_idx = getattr(page, "number", 0) + 1
            if progress_cb:
                progress_cb(p_idx - 1, total_p, f"Layout & OCR page {p_idx} of {total_p}...")
            out = exec_ocr_full(page, _gpu_full_ocr, dpi=dpi_val, language=language, keep_ocr_text=keep_ocr_text)
            if progress_cb:
                progress_cb(p_idx, total_p, f"Processed page {p_idx} of {total_p}")
            return out

        doc = pymupdf.open(input_path)
        try:
            md_text = pymupdf4llm.to_markdown(
                doc,
                ocr_dpi=dpi_val,
                use_ocr=True,
                ocr_function=_gpu_ocr_cb,
                page_separators=True,
            ).strip()
        finally:
            doc.close()
        engine_used = f"PyMuPDF Layout ({'CUDA' if layout_gpu else 'CPU'}) + {'GPU ' if use_gpu else ''}OCR"
        if layout_gpu:
            if ocr_pages == 0:
                gpu_provider = "CUDAExecutionProvider (PyMuPDF Layout)"
            elif ocr_provider == "CUDAExecutionProvider":
                gpu_provider = "CUDAExecutionProvider (PyMuPDF Layout + RapidOCR)"
            else:
                gpu_provider = f"CUDAExecutionProvider (PyMuPDF Layout) + {ocr_provider}"
        elif ocr_pages > 0:
            gpu_provider = ocr_provider
        else:
            gpu_provider = "CPU (PyMuPDF Layout)"
    elif engine == "ocr_only":
        if progress_cb:
            progress_cb(0, total_p, "Loading OCR model...")
        ocr_engine, gpu_provider = gpu_accel.get_ocr_engine(use_gpu=use_gpu)
        zoom = dpi_val / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        sections: list[str] = []
        doc = pymupdf.open(input_path)
        try:
            for idx, page in enumerate(doc, start=1):
                if progress_cb:
                    progress_cb(idx - 1, total_p, f"OCR page {idx} of {total_p}...")
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                img_np = _pixmap_to_rgb_array(pix)
                res_list, _ = ocr_engine(img_np)
                ocr_pages += 1
                body = _format_ocr_results_as_markdown(res_list)
                sections.append(f"## Page {idx}\n\n{body}")
                if progress_cb:
                    progress_cb(idx, total_p, f"OCR completed page {idx} of {total_p}")
        finally:
            doc.close()
        md_text = "\n\n---\n\n".join(sections).strip()
        engine_used = "GPU RapidOCR"
    else:
        # engine == "auto": Microsoft MarkItDown + GPU OCR fallback for scanned pages
        md_converter = MarkItDown()
        if not scanned_pages:
            if progress_cb:
                progress_cb(0, total_p, "Converting with Microsoft MarkItDown...")
            res = md_converter.convert(input_path)
            md_text = (res.markdown or "").strip()
            engine_used = "Microsoft MarkItDown"
            gpu_provider = "N/A (Native Text)"
        elif not native_pages:
            if progress_cb:
                progress_cb(0, total_p, "Scanned PDF detected — loading GPU OCR...")
            ocr_engine, gpu_provider = gpu_accel.get_ocr_engine(use_gpu=use_gpu)
            zoom = dpi_val / 72.0
            matrix = pymupdf.Matrix(zoom, zoom)
            sections = []
            doc = pymupdf.open(input_path)
            try:
                for idx, page in enumerate(doc, start=1):
                    if progress_cb:
                        progress_cb(idx - 1, total_p, f"OCR page {idx} of {total_p}...")
                    pix = page.get_pixmap(matrix=matrix, alpha=False)
                    img_np = _pixmap_to_rgb_array(pix)
                    res_list, _ = ocr_engine(img_np)
                    ocr_pages += 1
                    body = _format_ocr_results_as_markdown(res_list)
                    sections.append(f"## Page {idx}\n\n{body}")
                    if progress_cb:
                        progress_cb(idx, total_p, f"OCR completed page {idx} of {total_p}")
            finally:
                doc.close()
            md_text = "\n\n---\n\n".join(sections).strip()
            engine_used = "Microsoft MarkItDown + GPU OCR"
        else:
            if progress_cb:
                progress_cb(0, total_p, "Mixed PDF — running MarkItDown & GPU OCR...")
            ocr_engine, gpu_provider = gpu_accel.get_ocr_engine(use_gpu=use_gpu)
            zoom = dpi_val / 72.0
            matrix = pymupdf.Matrix(zoom, zoom)
            sections = []
            doc = pymupdf.open(input_path)
            try:
                for idx in range(page_count):
                    p_num = idx + 1
                    if idx in native_pages:
                        if progress_cb:
                            progress_cb(idx, total_p, f"MarkItDown page {p_num} of {total_p}...")
                        single = pymupdf.open()
                        single.insert_pdf(doc, from_page=idx, to_page=idx)
                        tmp_pdf = f"{output_path}.p{idx}.pdf"
                        single.save(tmp_pdf)
                        single.close()
                        try:
                            res = md_converter.convert(tmp_pdf)
                            body = (res.markdown or "").strip()
                        finally:
                            if os.path.exists(tmp_pdf):
                                os.remove(tmp_pdf)
                    else:
                        if progress_cb:
                            progress_cb(idx, total_p, f"GPU OCR page {p_num} of {total_p}...")
                        pix = doc[idx].get_pixmap(matrix=matrix, alpha=False)
                        img_np = _pixmap_to_rgb_array(pix)
                        res_list, _ = ocr_engine(img_np)
                        ocr_pages += 1
                        body = _format_ocr_results_as_markdown(res_list)
                    sections.append(f"## Page {p_num}\n\n{body}")
                    if progress_cb:
                        progress_cb(p_num, total_p, f"Completed page {p_num} of {total_p}")
            finally:
                doc.close()
            md_text = "\n\n---\n\n".join(sections).strip()
            engine_used = "Microsoft MarkItDown + GPU OCR (Hybrid)"

    Path(output_path).write_text(md_text, encoding="utf-8")
    if progress_cb:
        progress_cb(total_p, total_p, "Markdown ready")
    return {
        "original_size": original_size,
        "output_size": os.path.getsize(output_path),
        "page_count": page_count,
        "ocr_pages": ocr_pages,
        "gpu_provider": gpu_provider,
        "engine_used": engine_used,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        **count_text_metrics(md_text),
    }
