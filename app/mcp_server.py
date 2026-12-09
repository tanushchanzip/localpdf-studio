"""LocalPDF MCP Server — exposes offline GPU-accelerated PDF, OCR, and MarkItDown tools via MCP."""

from __future__ import annotations

import contextlib
import importlib.metadata
import json
import logging
import os
import sys
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Annotated, Any, TypeVar

from pydantic import Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Mount, Route
from starlette.types import Receive, Scope, Send

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.sse import SseServerTransport
from mcp.server.transport_security import TransportSecuritySettings

from app import gpu_accel, pdf_ops, pdf_ops_extra

BASE_DIR = Path(__file__).resolve().parent.parent

_LOCAL_ALLOWED_HOSTS = [
    "127.0.0.1",
    "127.0.0.1:*",
    "localhost",
    "localhost:*",
    "[::1]",
    "[::1]:*",
    "testserver",
    "testserver:*",
]

_LOCAL_ALLOWED_ORIGINS = [
    "http://127.0.0.1",
    "http://127.0.0.1:*",
    "http://localhost",
    "http://localhost:*",
    "http://[::1]",
    "http://[::1]:*",
    "http://testserver",
    "http://testserver:*",
]

TOOL_CATEGORIES: dict[str, str] = {
    "gpu_status": "System",
    "inspect_pdf": "Inspect",
    "inspect_pdf_deep": "Inspect",
    "export_bookmarks": "Inspect",
    "compress_pdf": "Optimize",
    "repair_pdf": "Optimize",
    "color_transform_pdf": "Optimize",
    "ocr_pdf": "OCR & MarkItDown",
    "pdf_to_markdown": "OCR & MarkItDown",
    "extract_text": "OCR & MarkItDown",
    "merge_pdfs": "Organize & Edit",
    "split_pdf": "Organize & Edit",
    "organize_pdf": "Organize & Edit",
    "rotate_pdf": "Organize & Edit",
    "crop_pdf": "Organize & Edit",
    "flatten_pdf": "Organize & Edit",
    "pdf_to_images": "Convert",
    "images_to_pdf": "Convert",
    "protect_pdf": "Security & Redact",
    "unlock_pdf": "Security & Redact",
    "watermark_pdf": "Security & Redact",
    "add_page_numbers": "Organize & Edit",
    "redact_pdf": "Security & Redact",
    "sanitize_pdf": "Security & Redact",
    "compare_pdfs": "Compare",
    "batch_process_pdfs": "Batch",
}

mcp_server = MCPServer(
    name="LocalPDF",
    title="LocalPDF — Offline PDF Studio",
    description=(
        "Offline GPU-accelerated PDF workbench powered by PyMuPDF, Pillow, "
        "ONNX Runtime CUDA/OpenCL, RapidOCR, and Microsoft MarkItDown."
    ),
    instructions=(
        "LocalPDF operates strictly on local filesystem paths with zero file size limits. "
        "Always supply valid local file paths. When output_path or output_dir is omitted, "
        "outputs are created alongside the input file."
    ),
    version="1.2.0",
)
mcp = mcp_server

_T = TypeVar("_T")


def _resolve_existing_file(path_str: str, label: str = "input file") -> Path:
    """Resolve and verify that an input file exists on disk."""
    if not path_str or not path_str.strip():
        raise ToolError(f"Missing {label} path.")
    path = Path(path_str).expanduser().resolve()
    if not path.is_file():
        pretty = label[:1].upper() + label[1:]
        raise ToolError(f"{pretty} not found: {path}")
    return path


def _resolve_output_path(
    reference_input: Path,
    output_path: str | None,
    default_suffix: str,
    default_ext: str | None = None,
) -> Path:
    """Resolve an explicit output_path or derive one next to reference_input."""
    if output_path and output_path.strip():
        out = Path(output_path).expanduser().resolve()
    else:
        ext = default_ext if default_ext is not None else reference_input.suffix
        out = reference_input.with_name(f"{reference_input.stem}{default_suffix}{ext}")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def _resolve_output_dir(reference_input: Path, output_dir: str | None, folder_suffix: str) -> Path:
    """Resolve an explicit output_dir or derive a directory next to reference_input."""
    if output_dir and output_dir.strip():
        out = Path(output_dir).expanduser().resolve()
    else:
        out = reference_input.parent / f"{reference_input.stem}_{folder_suffix}"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _run_tool(fn: Callable[[], _T]) -> _T:
    """Execute a synchronous PDF operation and convert domain errors into ToolError."""
    try:
        return fn()
    except ToolError:
        raise
    except (ValueError, FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        raise ToolError(str(exc)) from exc


def _read_text_preview(path: Path, max_chars: int) -> tuple[str, bool]:
    """Read UTF-8 text from path, optionally bounding length by max_chars."""
    text = path.read_text(encoding="utf-8")
    if max_chars > 0 and len(text) > max_chars:
        return text[:max_chars], True
    return text, False


@mcp_server.tool()
def gpu_status() -> dict[str, Any]:
    """Inspect local CUDA ONNX Runtime and OpenCV OpenCL GPU acceleration capabilities."""
    return _run_tool(gpu_accel.get_gpu_info)


@mcp_server.tool()
def inspect_pdf(
    input_path: Annotated[str, Field(description="Path to the local PDF file.")],
) -> dict[str, Any]:
    """Return page count, file size in bytes, and password protection status for a PDF."""
    src = _resolve_existing_file(input_path, "PDF file")
    res = _run_tool(lambda: pdf_ops.inspect_pdf(str(src)))
    return {"input_path": str(src), **res}


@mcp_server.tool()
def compress_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_compressed.pdf beside input."),
    ] = None,
    level: Annotated[
        str,
        Field(description="Compression preset: extreme, high, medium, low, lossless, or custom."),
    ] = "medium",
    dpi: Annotated[int | None, Field(description="Target DPI when level='custom' (36-600).")] = None,
    quality: Annotated[int | None, Field(description="JPEG quality when level='custom' (10-100).")] = None,
    grayscale: Annotated[bool, Field(description="Convert images to grayscale during compression.")] = False,
    subset_fonts: Annotated[bool, Field(description="Subset embedded fonts to save space.")] = True,
    use_gpu: Annotated[bool, Field(description="Use OpenCL GPU image downsampling when available.")] = True,
) -> dict[str, Any]:
    """Compress a PDF using OpenCL GPU image downsampling and PyMuPDF stream optimization."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_compressed", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops.compress_pdf(
            str(src),
            str(out),
            level=level,
            dpi=dpi,
            quality=quality,
            grayscale=grayscale,
            subset_fonts=subset_fonts,
            use_gpu=use_gpu,
        )
    )
    orig = max(1, stats.get("original_size", 0))
    saved_bytes = stats.get("original_size", 0) - stats.get("output_size", 0)
    return {
        "output_path": str(out),
        "saved_bytes": saved_bytes,
        "reduction_percent": round((saved_bytes / orig) * 100.0, 2),
        **stats,
    }


@mcp_server.tool()
def ocr_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_ocr.pdf beside input."),
    ] = None,
    dpi: Annotated[int, Field(description="Render DPI for OCR (100-400).")] = 200,
    mode: Annotated[
        str,
        Field(description="OCR mode: 'skip_existing' (skip searchable pages) or 'force_all'."),
    ] = "skip_existing",
    use_gpu: Annotated[bool, Field(description="Run RapidOCR on CUDA GPU when available.")] = True,
) -> dict[str, Any]:
    """Run GPU-accelerated RapidOCR and embed an invisible searchable text layer into a PDF."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_ocr", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops.ocr_pdf(
            str(src),
            str(out),
            dpi=dpi,
            mode=mode,
            use_gpu=use_gpu,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def pdf_to_markdown(
    input_path: Annotated[
        str,
        Field(description="Path to the local PDF, image, Office document, or HTML file."),
    ],
    output_path: Annotated[
        str | None,
        Field(description="Optional output .md path. Defaults to <stem>.md beside input."),
    ] = None,
    engine: Annotated[
        str,
        Field(description="Conversion engine: 'auto', 'markitdown', 'pymupdf_gpu', or 'ocr_only'."),
    ] = "auto",
    dpi: Annotated[int, Field(description="Render DPI for scanned pages / OCR (100-400).")] = 200,
    use_gpu: Annotated[bool, Field(description="Use CUDA GPU layout and RapidOCR models when available.")] = True,
    return_text: Annotated[bool, Field(description="Include converted Markdown content in the tool response.")] = True,
    max_chars: Annotated[
        int,
        Field(description="Max characters to include in inline 'markdown' field (0 for unlimited)."),
    ] = 200000,
) -> dict[str, Any]:
    """Convert PDFs, scanned documents, images, or Office files to Markdown via Microsoft MarkItDown and GPU OCR."""
    src = _resolve_existing_file(input_path, "input file")
    out = _resolve_output_path(src, output_path, "", ".md")
    stats = _run_tool(
        lambda: pdf_ops.convert_to_markdown(
            str(src),
            str(out),
            engine=engine,
            dpi=dpi,
            use_gpu=use_gpu,
        )
    )
    result: dict[str, Any] = {"output_path": str(out), **stats}
    if return_text:
        md_text, truncated = _read_text_preview(out, max_chars)
        result["markdown"] = md_text
        result["truncated"] = truncated
    return result


@mcp_server.tool()
def extract_text(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output text/markdown path. Defaults beside input."),
    ] = None,
    fmt: Annotated[str, Field(description="Output format: 'txt' or 'md'.")] = "txt",
    return_text: Annotated[bool, Field(description="Include extracted text in the tool response.")] = True,
    max_chars: Annotated[
        int,
        Field(description="Max characters to include in inline 'text' field (0 for unlimited)."),
    ] = 200000,
) -> dict[str, Any]:
    """Extract embedded text from every page of a PDF into plain text or Markdown with token counts."""
    src = _resolve_existing_file(input_path, "PDF file")
    ext_clean = "md" if fmt.lower() == "md" else "txt"
    out = _resolve_output_path(src, output_path, "_extracted", f".{ext_clean}")
    stats = _run_tool(lambda: pdf_ops.extract_text(str(src), str(out), fmt=ext_clean))
    result: dict[str, Any] = {"output_path": str(out), **stats}
    if return_text:
        text, truncated = _read_text_preview(out, max_chars)
        result["text"] = text
        result["truncated"] = truncated
    return result


@mcp_server.tool()
def merge_pdfs(
    input_paths: Annotated[list[str], Field(description="Ordered list of at least 2 local PDF file paths.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <first_stem>_merged.pdf."),
    ] = None,
) -> dict[str, Any]:
    """Merge multiple local PDFs in order into a single PDF document."""
    if len(input_paths) < 2:
        raise ToolError("Please provide at least 2 PDF files to merge.")
    resolved = [_resolve_existing_file(p, "PDF file") for p in input_paths]
    out = _resolve_output_path(resolved[0], output_path, "_merged", ".pdf")
    stats = _run_tool(lambda: pdf_ops.merge_pdfs([str(p) for p in resolved], str(out)))
    return {"output_path": str(out), "merged_files": len(resolved), **stats}


@mcp_server.tool()
def split_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_dir: Annotated[
        str | None,
        Field(description="Directory where split PDF or ZIP will be written. Defaults to <stem>_split."),
    ] = None,
    mode: Annotated[str, Field(description="Split mode: 'ranges', 'every_n', or 'all'.")] = "ranges",
    ranges: Annotated[str, Field(description="1-based page ranges like '1-3, 5, 7-end'.")] = "1-end",
    every_n: Annotated[int, Field(description="Chunk size when mode='every_n'.")] = 1,
    merge_ranges: Annotated[
        bool,
        Field(description="When mode='ranges', combine selected ranges into a single PDF instead of a ZIP."),
    ] = True,
) -> dict[str, Any]:
    """Split a PDF by page ranges, fixed page chunks, or individual pages."""
    src = _resolve_existing_file(input_path, "PDF file")
    out_dir = _resolve_output_dir(src, output_dir, "split")
    out_path, stats = _run_tool(
        lambda: pdf_ops.split_pdf(
            str(src),
            str(out_dir),
            mode=mode,
            ranges=ranges,
            every_n=every_n,
            merge_ranges=merge_ranges,
        )
    )
    return {"output_path": str(Path(out_path).resolve()), **stats}


@mcp_server.tool()
def organize_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    pages_json: Annotated[
        str,
        Field(description='JSON array of page specs, e.g. \'[{"page": 2, "rotate": 90}, {"page": 1, "rotate": 0}]\'.'),
    ],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_organized.pdf."),
    ] = None,
) -> dict[str, Any]:
    """Reorder, remove, and rotate individual pages of a PDF using a JSON page specification."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_organized", ".pdf")
    stats = _run_tool(lambda: pdf_ops.organize_pdf(str(src), str(out), pages_json=pages_json))
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def rotate_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_rotated.pdf."),
    ] = None,
    angle: Annotated[int, Field(description="Rotation angle in degrees (90, 180, or 270).")] = 90,
    pages: Annotated[str, Field(description="Page range string ('all' or e.g. '1-3, 5').")] = "all",
) -> dict[str, Any]:
    """Rotate all or selected pages of a PDF by 90, 180, or 270 degrees."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_rotated", ".pdf")
    stats = _run_tool(lambda: pdf_ops.rotate_pdf(str(src), str(out), angle=angle, pages=pages))
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def pdf_to_images(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_dir: Annotated[
        str | None,
        Field(description="Directory where image or ZIP output will be written. Defaults to <stem>_images."),
    ] = None,
    fmt: Annotated[str, Field(description="Image format: 'jpg' or 'png'.")] = "jpg",
    dpi: Annotated[int, Field(description="Render DPI (36-600).")] = 150,
    pages: Annotated[str, Field(description="Page range string ('all' or e.g. '1-3, 5').")] = "all",
) -> dict[str, Any]:
    """Render PDF pages to PNG or JPG image files (single image or ZIP archive)."""
    src = _resolve_existing_file(input_path, "PDF file")
    out_dir = _resolve_output_dir(src, output_dir, "images")
    out_path, stats = _run_tool(
        lambda: pdf_ops.pdf_to_images(str(src), str(out_dir), fmt=fmt, dpi=dpi, pages=pages)
    )
    return {"output_path": str(Path(out_path).resolve()), **stats}


@mcp_server.tool()
def images_to_pdf(
    input_paths: Annotated[list[str], Field(description="Ordered list of image file paths.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <first_stem>_images.pdf."),
    ] = None,
    page_size: Annotated[str, Field(description="Page sizing: 'fit', 'a4', or 'letter'.")] = "fit",
    margin: Annotated[int, Field(description="Page margin in points.")] = 0,
    use_gpu: Annotated[bool, Field(description="Use OpenCL GPU preprocessing when available.")] = True,
) -> dict[str, Any]:
    """Convert one or more images into a single PDF document."""
    if not input_paths:
        raise ToolError("Please provide at least one image path.")
    resolved = [_resolve_existing_file(p, "image file") for p in input_paths]
    out = _resolve_output_path(resolved[0], output_path, "_images", ".pdf")
    temp_sidecars = [Path(f"{p}.converted.jpg") for p in resolved if not Path(f"{p}.converted.jpg").exists()]

    def _run() -> dict[str, Any]:
        try:
            return pdf_ops.images_to_pdf(
                [str(p) for p in resolved],
                str(out),
                page_size=page_size,
                margin=margin,
                use_gpu=use_gpu,
            )
        finally:
            for sidecar in temp_sidecars:
                sidecar.unlink(missing_ok=True)

    stats = _run_tool(_run)
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def protect_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    password: Annotated[str, Field(description="User password required to open the encrypted PDF.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_protected.pdf."),
    ] = None,
    owner_password: Annotated[str, Field(description="Optional owner password (defaults to user password).")] = "",
) -> dict[str, Any]:
    """Encrypt a PDF with AES-256 password protection."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_protected", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops.protect_pdf(
            str(src),
            str(out),
            user_password=password,
            owner_password=owner_password,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def unlock_pdf(
    input_path: Annotated[str, Field(description="Path to the password-protected PDF file.")],
    password: Annotated[str, Field(description="Password to authenticate and remove encryption.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_unlocked.pdf."),
    ] = None,
) -> dict[str, Any]:
    """Remove password protection from an encrypted PDF given its password."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_unlocked", ".pdf")
    stats = _run_tool(lambda: pdf_ops.unlock_pdf(str(src), str(out), password=password))
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def watermark_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    text: Annotated[str, Field(description="Watermark text to stamp across pages.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_watermarked.pdf."),
    ] = None,
    opacity: Annotated[float, Field(description="Watermark opacity (0.05 to 1.0).")] = 0.25,
    angle: Annotated[int, Field(description="Rotation angle in degrees for center watermark.")] = 45,
    font_size: Annotated[int, Field(description="Font size in points (8-180).")] = 48,
    color: Annotated[str, Field(description="Hex RGB color string like '#888888'.")] = "#888888",
    position: Annotated[str, Field(description="Placement: 'center', 'top', or 'bottom'.")] = "center",
) -> dict[str, Any]:
    """Stamp a text watermark onto every page of a PDF."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_watermarked", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops.watermark_pdf(
            str(src),
            str(out),
            text=text,
            opacity=opacity,
            angle=angle,
            font_size=font_size,
            color=color,
            position=position,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def add_page_numbers(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_numbered.pdf."),
    ] = None,
    position: Annotated[
        str,
        Field(description="Placement: bottom-center, bottom-left, bottom-right, top-center, top-left, top-right."),
    ] = "bottom-center",
    start_num: Annotated[int, Field(description="Starting page number.")] = 1,
    fmt: Annotated[str, Field(description="Format template supporting {n} and {total}.")] = "{n} / {total}",
    font_size: Annotated[int, Field(description="Font size in points (6-48).")] = 11,
) -> dict[str, Any]:
    """Add formatted page numbers to every page of a PDF."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_numbered", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops.add_page_numbers(
            str(src),
            str(out),
            position=position,
            start_num=start_num,
            fmt=fmt,
            font_size=font_size,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def redact_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_redacted.pdf beside input."),
    ] = None,
    keywords: Annotated[str, Field(description="Comma- or newline-separated literal terms to redact.")] = "",
    regex_patterns: Annotated[str, Field(description="Newline-separated regex patterns to redact.")] = "",
    presets: Annotated[
        str,
        Field(description="Comma/space-separated PII presets: email, phone, ssn, credit_card, ipv4, date."),
    ] = "",
    case_sensitive: Annotated[bool, Field(description="Whether keyword and regex matching is case-sensitive.")] = False,
    fill_color: Annotated[str, Field(description="Hex RGB redaction box fill color (e.g. '#000000').")] = "#000000",
    replacement_text: Annotated[str, Field(description="Optional replacement label drawn inside redaction box.")] = "",
    bake_forms: Annotated[bool, Field(description="Bake AcroForm widget values before redacting.")] = True,
    scrub_metadata: Annotated[bool, Field(description="Also strip document Info & XMP metadata.")] = False,
    pages: Annotated[str, Field(description="Page range string ('all' or e.g. '1-3, 5').")] = "all",
) -> dict[str, Any]:
    """Permanently redact matching keywords, regex patterns, and PII presets using true PyMuPDF redactions."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_redacted", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops_extra.redact_pdf(
            str(src),
            str(out),
            keywords=keywords,
            regex_patterns=regex_patterns,
            presets=presets,
            case_sensitive=case_sensitive,
            fill_color=fill_color,
            replacement_text=replacement_text,
            bake_forms=bake_forms,
            scrub_metadata=scrub_metadata,
            pages=pages,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def compare_pdfs(
    input_path_a: Annotated[str, Field(description="Path to the baseline/original PDF file (Document A).")],
    input_path_b: Annotated[str, Field(description="Path to the modified/target PDF file (Document B).")],
    output_path: Annotated[
        str | None,
        Field(description="Output path when mode is 'pdf' or 'md'. Defaults beside Document A."),
    ] = None,
    mode: Annotated[str, Field(description="Output mode: 'json', 'pdf', or 'md'.")] = "json",
    dpi: Annotated[int, Field(description="Render DPI for visual pixel diff (72-300).")] = 120,
    include_visual: Annotated[
        bool,
        Field(description="When mode='json', include base64 PNG page/diff images (large payload). Always enabled for mode='pdf'."),
    ] = False,
    use_gpu: Annotated[bool, Field(description="Use OpenCV OpenCL GPU acceleration for visual diff.")] = True,
) -> dict[str, Any]:
    """Compare two PDFs page-by-page across text diffs and OpenCL visual pixel diffs."""
    src_a = _resolve_existing_file(input_path_a, "Document A PDF")
    src_b = _resolve_existing_file(input_path_b, "Document B PDF")
    mode_clean = (mode or "json").lower()
    out: Path | None = None
    if mode_clean in ("pdf", "md"):
        out = _resolve_output_path(src_a, output_path, f"_vs_{src_b.stem}_diff", f".{mode_clean}")

    res = _run_tool(
        lambda: pdf_ops_extra.compare_pdfs(
            str(src_a),
            str(src_b),
            output_path=str(out) if out is not None else None,
            mode=mode_clean,
            dpi=dpi,
            include_visual=include_visual,
            use_gpu=use_gpu,
        )
    )
    if out is not None:
        result: dict[str, Any] = {"output_path": str(out), **res}
        if mode_clean == "md":
            md_text, truncated = _read_text_preview(out, 200000)
            result["markdown"] = md_text
            result["truncated"] = truncated
        return result
    return res


@mcp_server.tool()
def inspect_pdf_deep(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    password: Annotated[str, Field(description="Optional password if the PDF is encrypted.")] = "",
) -> dict[str, Any]:
    """Inspect deep PDF structure: Info metadata, XMP XML, permissions, JS flags, embedded files, fonts, page sizes, and outline."""
    src = _resolve_existing_file(input_path, "PDF file")
    res = _run_tool(lambda: pdf_ops_extra.inspect_pdf_deep(str(src), password=password))
    return {"input_path": str(src), **res}


@mcp_server.tool()
def export_bookmarks(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional file path to save the exported outline (.json or .md)."),
    ] = None,
    fmt: Annotated[str, Field(description="Export format: 'json' or 'md'.")] = "json",
) -> dict[str, Any]:
    """Extract PDF bookmarks/outline table of contents as structured JSON or indented Markdown."""
    src = _resolve_existing_file(input_path, "PDF file")
    fmt_clean = (fmt or "json").lower()
    out: Path | None = None
    if output_path and output_path.strip():
        out = _resolve_output_path(src, output_path, "_bookmarks", f".{fmt_clean}")
    res = _run_tool(
        lambda: pdf_ops_extra.export_bookmarks(
            str(src),
            output_path=str(out) if out is not None else None,
            fmt=fmt_clean,
        )
    )
    if out is not None:
        return {"output_path": str(out), **res}
    return res


@mcp_server.tool()
def sanitize_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_sanitized.pdf beside input."),
    ] = None,
    mode: Annotated[str, Field(description="Sanitize mode: 'strip_all', 'metadata_only', or 'edit_metadata'.")] = "strip_all",
    strip_metadata: Annotated[bool, Field(description="Strip standard PDF Info dictionary metadata.")] = True,
    strip_xmp: Annotated[bool, Field(description="Strip embedded XMP XML metadata.")] = True,
    strip_js: Annotated[bool, Field(description="Strip JavaScript actions.")] = True,
    strip_embedded: Annotated[bool, Field(description="Strip embedded/attached files.")] = True,
    strip_annotations: Annotated[bool, Field(description="Strip page annotations.")] = False,
    strip_links: Annotated[bool, Field(description="Strip hyperlinks.")] = False,
    strip_hidden_text: Annotated[bool, Field(description="Strip hidden/OCR text layers.")] = False,
    title: Annotated[str | None, Field(description="New title when mode='edit_metadata'.")] = None,
    author: Annotated[str | None, Field(description="New author when mode='edit_metadata'.")] = None,
    subject: Annotated[str | None, Field(description="New subject when mode='edit_metadata'.")] = None,
    keywords: Annotated[str | None, Field(description="New keywords when mode='edit_metadata'.")] = None,
) -> dict[str, Any]:
    """Sanitize a PDF by scrubbing metadata, XMP, JavaScript, embedded files, annotations, or editing Info fields."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_sanitized", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops_extra.sanitize_pdf(
            str(src),
            str(out),
            mode=mode,
            strip_metadata=strip_metadata,
            strip_xmp=strip_xmp,
            strip_js=strip_js,
            strip_embedded=strip_embedded,
            strip_annotations=strip_annotations,
            strip_links=strip_links,
            strip_hidden_text=strip_hidden_text,
            title=title,
            author=author,
            subject=subject,
            keywords=keywords,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def flatten_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_flattened.pdf beside input."),
    ] = None,
    flatten_forms: Annotated[bool, Field(description="Bake interactive AcroForm fields into page content.")] = True,
    flatten_annots: Annotated[bool, Field(description="Bake annotations into page content.")] = True,
    rasterize: Annotated[bool, Field(description="Rasterize pages to non-editable images after baking.")] = False,
    dpi: Annotated[int, Field(description="Rasterization DPI when rasterize=True (72-400).")] = 150,
) -> dict[str, Any]:
    """Flatten interactive form widgets and annotations into static PDF content."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_flattened", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops_extra.flatten_pdf(
            str(src),
            str(out),
            flatten_forms=flatten_forms,
            flatten_annots=flatten_annots,
            rasterize=rasterize,
            dpi=dpi,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def crop_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_cropped.pdf beside input."),
    ] = None,
    mode: Annotated[str, Field(description="Crop mode: 'auto_trim' (whitespace trim) or 'margins'.")] = "auto_trim",
    top: Annotated[float, Field(description="Top margin inset when mode='margins'.")] = 0.0,
    right: Annotated[float, Field(description="Right margin inset when mode='margins'.")] = 0.0,
    bottom: Annotated[float, Field(description="Bottom margin inset when mode='margins'.")] = 0.0,
    left: Annotated[float, Field(description="Left margin inset when mode='margins'.")] = 0.0,
    unit: Annotated[str, Field(description="Margin unit when mode='margins': 'pt' or 'pct'.")] = "pt",
    padding: Annotated[float, Field(description="Whitespace padding in points when mode='auto_trim'.")] = 12.0,
    pages: Annotated[str, Field(description="Page range string ('all' or e.g. '1-3, 5').")] = "all",
    use_gpu: Annotated[bool, Field(description="Use OpenCV OpenCL pixel bounds fallback for scanned pages.")] = True,
) -> dict[str, Any]:
    """Crop PDF pages via automatic whitespace trimming or explicit margin insets."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_cropped", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops_extra.crop_pdf(
            str(src),
            str(out),
            mode=mode,
            top=top,
            right=right,
            bottom=bottom,
            left=left,
            unit=unit,
            padding=padding,
            pages=pages,
            use_gpu=use_gpu,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def color_transform_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_<operation>.pdf beside input."),
    ] = None,
    operation: Annotated[str, Field(description="Color transform: 'grayscale', 'invert', or 'high_contrast'.")] = "grayscale",
    method: Annotated[str, Field(description="Processing method: 'auto', 'raster_gpu', or 'images_only'.")] = "auto",
    dpi: Annotated[int, Field(description="Render DPI when rasterizing pages (72-400).")] = 150,
    quality: Annotated[int, Field(description="JPEG encoding quality (30-100).")] = 85,
    pages: Annotated[str, Field(description="Page range string ('all' or e.g. '1-3, 5').")] = "all",
    use_gpu: Annotated[bool, Field(description="Use OpenCV OpenCL GPU acceleration when available.")] = True,
) -> dict[str, Any]:
    """Transform PDF colors (grayscale, dark-mode invert, or CLAHE high-contrast) using OpenCL GPU."""
    src = _resolve_existing_file(input_path, "PDF file")
    op_tag = (operation or "grayscale").lower()
    out = _resolve_output_path(src, output_path, f"_{op_tag}", ".pdf")
    stats = _run_tool(
        lambda: pdf_ops_extra.color_transform_pdf(
            str(src),
            str(out),
            operation=operation,
            method=method,
            dpi=dpi,
            quality=quality,
            pages=pages,
            use_gpu=use_gpu,
        )
    )
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def repair_pdf(
    input_path: Annotated[str, Field(description="Path to the input PDF file.")],
    output_path: Annotated[
        str | None,
        Field(description="Optional output PDF path. Defaults to <stem>_repaired.pdf beside input."),
    ] = None,
) -> dict[str, Any]:
    """Repair and rebuild PDF xref tables, clean content streams, and compact object streams."""
    src = _resolve_existing_file(input_path, "PDF file")
    out = _resolve_output_path(src, output_path, "_repaired", ".pdf")
    stats = _run_tool(lambda: pdf_ops_extra.repair_pdf(str(src), str(out)))
    return {"output_path": str(out), **stats}


@mcp_server.tool()
def batch_process_pdfs(
    input_paths: Annotated[list[str], Field(description="List of local PDF/file paths to process in batch.")],
    output_zip_path: Annotated[
        str | None,
        Field(description="Optional output .zip archive path. Defaults to batch_<operation>.zip beside first input."),
    ] = None,
    operation: Annotated[
        str,
        Field(
            description=(
                "Batch operation: 'compress', 'ocr-pdf', 'markitdown', 'flatten', "
                "'sanitize', 'crop', 'grayscale', 'invert', 'high_contrast', or 'repair'."
            )
        ),
    ] = "compress",
    params: Annotated[
        dict[str, Any] | None,
        Field(description="Optional per-operation parameter dict (e.g. {'level': 'high'} or {'dpi': 200})."),
    ] = None,
    use_gpu: Annotated[bool, Field(description="Use CUDA/OpenCL GPU acceleration when available.")] = True,
) -> dict[str, Any]:
    """Process multiple PDFs in batch and package outputs plus batch_report.json into a ZIP archive."""
    if not input_paths:
        raise ToolError("Please provide at least one file path for batch processing.")
    resolved = [_resolve_existing_file(p, "input file") for p in input_paths]
    op_clean = (operation or "compress").lower().replace("/", "-")
    if output_zip_path and output_zip_path.strip():
        out_zip = Path(output_zip_path).expanduser().resolve()
    else:
        out_zip = resolved[0].parent / f"batch_{op_clean}.zip"
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    stats = _run_tool(
        lambda: pdf_ops_extra.batch_process_pdfs(
            [str(p) for p in resolved],
            str(out_zip),
            operation=operation,
            params=params,
            use_gpu=use_gpu,
        )
    )
    return {"output_zip_path": str(out_zip), **stats}


class _NoOpResponse(Response):
    """Sentinel response because the delegated ASGI sub-app already sent the full HTTP response."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        return


def _build_local_security() -> TransportSecuritySettings:
    """Allow localhost/127.0.0.1/IPv6 loopback and TestClient hosts while blocking DNS rebinding."""
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=_LOCAL_ALLOWED_HOSTS,
        allowed_origins=_LOCAL_ALLOWED_ORIGINS,
    )


def get_mcp_asgi_app(
    *,
    json_response: bool = True,
    stateless_http: bool = False,
) -> Starlette:
    """Build an ASGI Starlette app serving both Streamable HTTP ('/') and legacy SSE ('/sse')."""
    security = _build_local_security()
    streamable_app = mcp_server.streamable_http_app(
        streamable_http_path="/",
        json_response=json_response,
        stateless_http=stateless_http,
        transport_security=security,
    )
    sse = SseServerTransport("/messages/", security_settings=security)

    async def _sse_endpoint(request: Request) -> Response:
        async with sse.connect_sse(request.scope, request.receive, request._send) as streams:
            await mcp_server._lowlevel_server.run(
                streams[0],
                streams[1],
                mcp_server._lowlevel_server.create_initialization_options(),
            )
        return Response()

    routes = [
        *streamable_app.routes,
        Route("/sse", endpoint=_sse_endpoint, methods=["GET"]),
        Mount("/messages/", app=sse.handle_post_message),
    ]
    return Starlette(
        debug=mcp_server.settings.debug,
        routes=routes,
        middleware=list(streamable_app.user_middleware),
        lifespan=lambda _app: mcp_server.session_manager.run(),
    )


@contextlib.asynccontextmanager
async def get_mcp_lifespan() -> AsyncIterator[None]:
    """Async context manager that runs the StreamableHTTP session manager for mounted FastAPI apps."""
    try:
        sm = mcp_server.session_manager
    except RuntimeError:
        get_mcp_asgi_app()
        sm = mcp_server.session_manager
    async with sm.run():
        yield


def mount_mcp(
    fastapi_app: Any,
    path: str = "/mcp",
    *,
    json_response: bool = True,
    stateless_http: bool = False,
) -> Starlette:
    """Mount LocalPDF's MCP ASGI app on FastAPI with zero-redirect exact-path handling."""
    clean_path = "/" + path.strip("/")
    mcp_asgi = get_mcp_asgi_app(json_response=json_response, stateless_http=stateless_http)

    async def _exact_root(request: Request) -> Response:
        scope = dict(request.scope)
        scope["path"] = "/"
        scope["raw_path"] = b"/"
        scope["root_path"] = ""
        await mcp_asgi(scope, request.receive, request._send)
        return _NoOpResponse()

    fastapi_app.add_route(clean_path, _exact_root, methods=["GET", "POST", "DELETE"], include_in_schema=False)
    fastapi_app.mount(clean_path, mcp_asgi, name="mcp")
    return mcp_asgi


def get_mcp_catalog(
    base_url: str = "http://127.0.0.1:8000",
    project_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return MCP server metadata, transport endpoints, live tool schemas, and copyable client configs."""
    clean_base = (base_url or "http://127.0.0.1:8000").rstrip("/")
    proj_path = str(Path(project_dir).resolve() if project_dir is not None else BASE_DIR)

    try:
        sdk_version = importlib.metadata.version("mcp")
    except Exception:
        sdk_version = "unknown"

    tools_info: list[dict[str, Any]] = []
    for tool in mcp_server._tool_manager.list_tools():
        tools_info.append(
            {
                "name": tool.name,
                "title": tool.title or tool.name,
                "category": TOOL_CATEGORIES.get(tool.name, "General"),
                "description": (tool.description or "").strip(),
                "input_schema": tool.parameters,
                "output_schema": tool.output_schema,
            }
        )

    stdio_entry = {
        "command": "uv",
        "args": ["run", "--directory", proj_path, "python", "-m", "app.mcp_server"],
    }

    return {
        "status": "ready",
        "server_name": mcp_server.name,
        "title": mcp_server.title,
        "version": mcp_server.version,
        "mcp_sdk_version": sdk_version,
        "transports": {
            "stdio": {
                "command": "uv",
                "args": stdio_entry["args"],
                "python_executable": sys.executable,
                "python_args": ["-m", "app.mcp_server"],
                "cwd": proj_path,
            },
            "streamable_http": {
                "url": f"{clean_base}/mcp",
                "url_trailing_slash": f"{clean_base}/mcp/",
                "mount_path": "/mcp",
                "json_response": True,
            },
            "sse": {
                "url": f"{clean_base}/mcp/sse",
                "messages_url": f"{clean_base}/mcp/messages/",
            },
        },
        "tool_count": len(tools_info),
        "tools": tools_info,
        "configs": {
            "antigravity": {
                "mcpServers": {
                    "localpdf": {"serverUrl": f"{clean_base}/mcp"},
                    "localpdf-stdio": stdio_entry,
                }
            },
            "claude_desktop": {
                "mcpServers": {
                    "localpdf": stdio_entry,
                }
            },
            "cursor": {
                "mcpServers": {
                    "localpdf": {"url": f"{clean_base}/mcp"},
                    "localpdf-stdio": stdio_entry,
                }
            },
            "vscode": {
                "servers": {
                    "localpdf": {"type": "http", "url": f"{clean_base}/mcp"},
                    "localpdf-stdio": {"type": "stdio", **stdio_entry},
                }
            },
        },
    }


def _configure_stdio_logging() -> None:
    """Keep all Python/library log output on stderr so stdout stays clean JSON-RPC."""
    logging.basicConfig(
        level=logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=True,
    )


def main() -> None:
    """Run LocalPDF MCP server over stdio transport (`uv run python -m app.mcp_server`)."""
    _configure_stdio_logging()
    os.environ.setdefault("ORT_LOG_SEVERITY_LEVEL", "3")
    gpu_accel.init_gpu_runtime()
    mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
