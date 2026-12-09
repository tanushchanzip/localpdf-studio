"""FastAPI backend for Offline PDF Studio — GPU accelerated & zero upload limits."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
import urllib.parse
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app import gpu_accel, mcp_server, pdf_ops, pdf_ops_extra, progress

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize GPU runtime and MCP StreamableHTTP session manager."""
    gpu_accel.init_gpu_runtime()
    async with mcp_server.get_mcp_lifespan():
        yield


app = FastAPI(title="LocalPDF — Offline PDF Studio", version="1.2.0", lifespan=_lifespan)


def _cleanup_dir(path: str) -> None:
    shutil.rmtree(path, ignore_errors=True)


async def _save_upload(upload: UploadFile, dest_dir: str, fallback_name: str = "input.pdf") -> str:
    """Stream an UploadFile to disk in chunks so huge PDFs don't exhaust RAM."""
    safe_name = Path(upload.filename or fallback_name).name
    dest_path = os.path.join(dest_dir, safe_name)
    counter = 1
    stem = Path(safe_name).stem
    suffix = Path(safe_name).suffix
    while os.path.exists(dest_path):
        dest_path = os.path.join(dest_dir, f"{stem}_{counter}{suffix}")
        counter += 1

    with open(dest_path, "wb") as out_f:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            out_f.write(chunk)
    await upload.close()
    return dest_path


_EXPOSE_HEADERS = (
    "X-Original-Size, X-Output-Size, X-Page-Count, "
    "X-Gpu-Provider, X-Engine-Used, X-Ocr-Pages, X-Elapsed-Ms, "
    "X-Token-Count, X-Token-Count-Cl100k, X-Word-Count, X-Char-Count, "
    "X-Redacted-Count, X-Pages-Redacted, X-Sanitized-Items, "
    "X-Flattened-Widgets, X-Flattened-Annots, X-Cropped-Pages, X-Transformed-Pages, "
    "X-Similarity, X-Changed-Pages, X-Added-Lines, X-Removed-Lines, "
    "X-Batch-Total, X-Batch-Succeeded, X-Batch-Failed, Content-Disposition"
)

_OPTIONAL_STAT_HEADERS: tuple[tuple[str, str], ...] = (
    ("token_count", "X-Token-Count"),
    ("token_count_cl100k", "X-Token-Count-Cl100k"),
    ("word_count", "X-Word-Count"),
    ("char_count", "X-Char-Count"),
    ("redacted_count", "X-Redacted-Count"),
    ("pages_redacted", "X-Pages-Redacted"),
    ("sanitized_summary", "X-Sanitized-Items"),
    ("flattened_widgets", "X-Flattened-Widgets"),
    ("flattened_annots", "X-Flattened-Annots"),
    ("cropped_pages", "X-Cropped-Pages"),
    ("transformed_pages", "X-Transformed-Pages"),
    ("similarity", "X-Similarity"),
    ("changed_pages", "X-Changed-Pages"),
    ("added_lines", "X-Added-Lines"),
    ("removed_lines", "X-Removed-Lines"),
    ("batch_total", "X-Batch-Total"),
    ("batch_succeeded", "X-Batch-Succeeded"),
    ("batch_failed", "X-Batch-Failed"),
)


def _content_disposition(download_name: str) -> str:
    """Build RFC 6266 Content-Disposition with ASCII fallback filename and UTF-8 filename*."""
    quoted = urllib.parse.quote(download_name)
    if quoted == download_name and not any(ch in download_name for ch in ('"', "\\", ";", "\r", "\n")):
        return f'attachment; filename="{download_name}"'
    ascii_chars = [
        ch if (32 <= ord(ch) < 127 and ch not in ('"', "\\", ";")) else "_"
        for ch in download_name
    ]
    ascii_name = "".join(ascii_chars).strip() or "output"
    return f'attachment; filename="{ascii_name}"; filename*=utf-8\'\'{quoted}'


def _file_response(
    file_path: str,
    download_name: str,
    media_type: str,
    stats: dict[str, Any],
    workdir: str,
    background_tasks: BackgroundTasks,
) -> FileResponse:
    background_tasks.add_task(_cleanup_dir, workdir)
    headers = {
        "Content-Disposition": _content_disposition(download_name),
        "X-Original-Size": str(stats.get("original_size", 0)),
        "X-Output-Size": str(stats.get("output_size", 0)),
        "X-Page-Count": str(stats.get("page_count", 0)),
        "X-Gpu-Provider": str(stats.get("gpu_provider", "")),
        "X-Engine-Used": str(stats.get("engine_used", "")),
        "X-Ocr-Pages": str(stats.get("ocr_pages", 0)),
        "X-Elapsed-Ms": str(stats.get("elapsed_ms", 0)),
        "Access-Control-Expose-Headers": _EXPOSE_HEADERS,
    }
    for stat_key, header_name in _OPTIONAL_STAT_HEADERS:
        if stat_key in stats and stats[stat_key] is not None:
            headers[header_name] = str(stats[stat_key])
    return FileResponse(
        path=file_path,
        filename=download_name,
        media_type=media_type,
        headers=headers,
    )


@app.get("/api/system-info")
def api_system_info() -> dict[str, Any]:
    return gpu_accel.get_gpu_info()


@app.get("/api/progress/{job_id}")
def api_progress(job_id: str) -> dict[str, Any]:
    return progress.get_progress(job_id)


@app.get("/api/progress-stream/{job_id}")
async def api_progress_stream(job_id: str) -> StreamingResponse:
    async def _gen():
        last_payload = ""
        for _ in range(3600):  # up to ~9 minutes at 150ms
            state = progress.get_progress(job_id)
            payload = json.dumps(state)
            if payload != last_payload:
                last_payload = payload
                yield f"data: {payload}\n\n"
            if state.get("done"):
                break
            await asyncio.sleep(0.15)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/inspect")
async def api_inspect(file: UploadFile = File(...)) -> dict[str, Any]:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        return pdf_ops.inspect_pdf(in_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _cleanup_dir(workdir)


@app.post("/api/thumbnail")
async def api_thumbnail(
    file: UploadFile = File(...),
    page: int = Form(1),
    max_width: int = Form(240),
) -> Response:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        png_bytes = pdf_ops.render_thumbnail(in_path, page_num=page, max_width=max_width)
        return Response(content=png_bytes, media_type="image/png")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _cleanup_dir(workdir)


@app.post("/api/compress")
async def api_compress(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    level: str = Form("medium"),
    dpi: int | None = Form(None),
    quality: int | None = Form(None),
    grayscale: bool = Form(False),
    subset_fonts: bool = Form(True),
    use_gpu: bool = Form(True),
    job_id: str | None = Form(None),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_compressed.pdf")

        def _cb(cur: int, tot: int, msg: str) -> None:
            progress.set_progress(job_id, cur, tot, msg)

        stats = await run_in_threadpool(
            pdf_ops.compress_pdf,
            in_path,
            out_path,
            level=level,
            dpi=dpi,
            quality=quality,
            grayscale=grayscale,
            subset_fonts=subset_fonts,
            use_gpu=use_gpu,
            progress_cb=_cb if job_id else None,
        )
        progress.set_progress(job_id, 1, 1, "Compression complete", done=True)
        return _file_response(
            out_path,
            f"{stem}_compressed.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/ocr-pdf")
async def api_ocr_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    dpi: int = Form(200),
    mode: str = Form("skip_existing"),
    use_gpu: bool = Form(True),
    job_id: str | None = Form(None),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_ocr.pdf")

        def _cb(cur: int, tot: int, msg: str) -> None:
            progress.set_progress(job_id, cur, tot, msg)

        stats = await run_in_threadpool(
            pdf_ops.ocr_pdf,
            in_path,
            out_path,
            dpi=dpi,
            mode=mode,
            use_gpu=use_gpu,
            progress_cb=_cb if job_id else None,
        )
        progress.set_progress(job_id, 1, 1, "OCR complete", done=True)
        return _file_response(
            out_path,
            f"{stem}_ocr.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/markitdown")
async def api_markitdown(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    engine: str = Form("auto"),
    dpi: int = Form(200),
    use_gpu: bool = Form(True),
    job_id: str | None = Form(None),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}.md")

        def _cb(cur: int, tot: int, msg: str) -> None:
            progress.set_progress(job_id, cur, tot, msg)

        stats = await run_in_threadpool(
            pdf_ops.convert_to_markdown,
            in_path,
            out_path,
            engine=engine,
            dpi=dpi,
            use_gpu=use_gpu,
            progress_cb=_cb if job_id else None,
        )
        progress.set_progress(job_id, 1, 1, "Markdown conversion complete", done=True)
        return _file_response(
            out_path,
            f"{stem}.md",
            "text/markdown; charset=utf-8",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/merge")
async def api_merge(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_paths = [await _save_upload(f, workdir, f"doc_{i}.pdf") for i, f in enumerate(files)]
        out_path = os.path.join(workdir, "merged.pdf")
        stats = pdf_ops.merge_pdfs(in_paths, out_path)
        return _file_response(
            out_path,
            "merged.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/split")
async def api_split(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    mode: str = Form("ranges"),
    ranges: str = Form("1-end"),
    every_n: int = Form(1),
    merge_ranges: bool = Form(True),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path, stats = pdf_ops.split_pdf(
            in_path,
            workdir,
            mode=mode,
            ranges=ranges,
            every_n=every_n,
            merge_ranges=merge_ranges,
        )
        is_zip = stats.get("is_zip", False)
        dl_name = f"{stem}_split.zip" if is_zip else f"{stem}_split.pdf"
        media = "application/zip" if is_zip else "application/pdf"
        return _file_response(out_path, dl_name, media, stats, workdir, background_tasks)
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/organize")
async def api_organize(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    pages_json: str = Form(...),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_organized.pdf")
        stats = pdf_ops.organize_pdf(in_path, out_path, pages_json)
        return _file_response(
            out_path,
            f"{stem}_organized.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/rotate")
async def api_rotate(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    angle: int = Form(90),
    pages: str = Form("all"),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_rotated.pdf")
        stats = pdf_ops.rotate_pdf(in_path, out_path, angle=angle, pages=pages)
        return _file_response(
            out_path,
            f"{stem}_rotated.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/pdf-to-images")
async def api_pdf_to_images(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    fmt: str = Form("jpg"),
    dpi: int = Form(150),
    pages: str = Form("all"),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path, stats = pdf_ops.pdf_to_images(in_path, workdir, fmt=fmt, dpi=dpi, pages=pages)
        ext = stats.get("ext", "zip")
        media = "application/zip" if ext == "zip" else f"image/{'jpeg' if ext == 'jpg' else 'png'}"
        return _file_response(out_path, f"{stem}_images.{ext}", media, stats, workdir, background_tasks)
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/images-to-pdf")
async def api_images_to_pdf(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    page_size: str = Form("fit"),
    margin: int = Form(0),
    use_gpu: bool = Form(True),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_paths = [await _save_upload(f, workdir, f"img_{i}.png") for i, f in enumerate(files)]
        out_path = os.path.join(workdir, "images.pdf")
        stats = pdf_ops.images_to_pdf(in_paths, out_path, page_size=page_size, margin=margin, use_gpu=use_gpu)
        return _file_response(
            out_path,
            "images.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/protect")
async def api_protect(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    password: str = Form(...),
    owner_password: str = Form(""),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_protected.pdf")
        stats = pdf_ops.protect_pdf(in_path, out_path, user_password=password, owner_password=owner_password)
        return _file_response(
            out_path,
            f"{stem}_protected.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/unlock")
async def api_unlock(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    password: str = Form(...),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_unlocked.pdf")
        stats = pdf_ops.unlock_pdf(in_path, out_path, password=password)
        return _file_response(
            out_path,
            f"{stem}_unlocked.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/watermark")
async def api_watermark(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    text: str = Form(...),
    opacity: float = Form(0.25),
    angle: int = Form(45),
    font_size: int = Form(48),
    color: str = Form("#888888"),
    position: str = Form("center"),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_watermarked.pdf")
        stats = pdf_ops.watermark_pdf(
            in_path,
            out_path,
            text=text,
            opacity=opacity,
            angle=angle,
            font_size=font_size,
            color=color,
            position=position,
        )
        return _file_response(
            out_path,
            f"{stem}_watermarked.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/page-numbers")
async def api_page_numbers(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    position: str = Form("bottom-center"),
    start_num: int = Form(1),
    fmt: str = Form("{n} / {total}"),
    font_size: int = Form(11),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_numbered.pdf")
        stats = pdf_ops.add_page_numbers(
            in_path,
            out_path,
            position=position,
            start_num=start_num,
            fmt=fmt,
            font_size=font_size,
        )
        return _file_response(
            out_path,
            f"{stem}_numbered.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/extract-text")
async def api_extract_text(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    fmt: str = Form("txt"),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        ext = "md" if fmt == "md" else "txt"
        out_path = os.path.join(workdir, f"{stem}.{ext}")
        stats = pdf_ops.extract_text(in_path, out_path, fmt=ext)
        media = "text/markdown" if ext == "md" else "text/plain"
        return _file_response(out_path, f"{stem}.{ext}", media, stats, workdir, background_tasks)
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/redact")
async def api_redact(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    keywords: str = Form(""),
    regex_patterns: str = Form(""),
    presets: str = Form(""),
    case_sensitive: bool = Form(False),
    fill_color: str = Form("#000000"),
    replacement_text: str = Form(""),
    bake_forms: bool = Form(True),
    scrub_metadata: bool = Form(False),
    pages: str = Form("all"),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_redacted.pdf")
        stats = await run_in_threadpool(
            pdf_ops_extra.redact_pdf,
            in_path,
            out_path,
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
        return _file_response(
            out_path,
            f"{stem}_redacted.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/compare")
async def api_compare(
    background_tasks: BackgroundTasks,
    file_a: UploadFile = File(...),
    file_b: UploadFile = File(...),
    mode: str = Form("json"),
    dpi: int = Form(120),
    include_visual: bool = Form(True),
    use_gpu: bool = Form(True),
    job_id: str | None = Form(None),
) -> Response:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    mode_clean = (mode or "json").lower()
    try:
        path_a = await _save_upload(file_a, workdir, "doc_a.pdf")
        path_b = await _save_upload(file_b, workdir, "doc_b.pdf")
        stem_a = Path(path_a).stem
        stem_b = Path(path_b).stem

        def _cb(cur: int, tot: int, msg: str) -> None:
            progress.set_progress(job_id, cur, tot, msg)

        if mode_clean == "json":
            result = await run_in_threadpool(
                pdf_ops_extra.compare_pdfs,
                path_a,
                path_b,
                output_path=None,
                mode="json",
                dpi=dpi,
                include_visual=include_visual,
                use_gpu=use_gpu,
                progress_cb=_cb if job_id else None,
            )
            progress.set_progress(job_id, 1, 1, "Comparison complete", done=True)
            _cleanup_dir(workdir)
            return JSONResponse(content=result)

        ext = "pdf" if mode_clean == "pdf" else "md"
        media = "application/pdf" if ext == "pdf" else "text/markdown; charset=utf-8"
        dl_name = f"{stem_a}_vs_{stem_b}_diff.{ext}"
        out_path = os.path.join(workdir, dl_name)
        stats = await run_in_threadpool(
            pdf_ops_extra.compare_pdfs,
            path_a,
            path_b,
            output_path=out_path,
            mode=mode_clean,
            dpi=dpi,
            include_visual=include_visual,
            use_gpu=use_gpu,
            progress_cb=_cb if job_id else None,
        )
        progress.set_progress(job_id, 1, 1, "Comparison complete", done=True)
        return _file_response(out_path, dl_name, media, stats, workdir, background_tasks)
    except ValueError as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/inspect-deep")
async def api_inspect_deep(
    file: UploadFile = File(...),
    password: str = Form(""),
) -> dict[str, Any]:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        return await run_in_threadpool(pdf_ops_extra.inspect_pdf_deep, in_path, password=password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        _cleanup_dir(workdir)


@app.post("/api/bookmarks")
async def api_bookmarks(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    fmt: str = Form("json"),
) -> Response:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    fmt_clean = (fmt or "json").lower()
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        if fmt_clean == "md":
            out_path = os.path.join(workdir, f"{stem}_outline.md")
            stats = await run_in_threadpool(
                pdf_ops_extra.export_bookmarks, in_path, output_path=out_path, fmt="md"
            )
            return _file_response(
                out_path,
                f"{stem}_outline.md",
                "text/markdown; charset=utf-8",
                stats,
                workdir,
                background_tasks,
            )
        result = await run_in_threadpool(
            pdf_ops_extra.export_bookmarks, in_path, output_path=None, fmt=fmt_clean
        )
        _cleanup_dir(workdir)
        return JSONResponse(content=result)
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/sanitize")
async def api_sanitize(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    mode: str = Form("strip_all"),
    strip_metadata: bool = Form(True),
    strip_xmp: bool = Form(True),
    strip_js: bool = Form(True),
    strip_embedded: bool = Form(True),
    strip_annotations: bool = Form(False),
    strip_links: bool = Form(False),
    strip_hidden_text: bool = Form(False),
    title: str | None = Form(None),
    author: str | None = Form(None),
    subject: str | None = Form(None),
    keywords: str | None = Form(None),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_sanitized.pdf")
        stats = await run_in_threadpool(
            pdf_ops_extra.sanitize_pdf,
            in_path,
            out_path,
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
        return _file_response(
            out_path,
            f"{stem}_sanitized.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/flatten")
async def api_flatten(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    flatten_forms: bool = Form(True),
    flatten_annots: bool = Form(True),
    rasterize: bool = Form(False),
    dpi: int = Form(150),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_flattened.pdf")
        stats = await run_in_threadpool(
            pdf_ops_extra.flatten_pdf,
            in_path,
            out_path,
            flatten_forms=flatten_forms,
            flatten_annots=flatten_annots,
            rasterize=rasterize,
            dpi=dpi,
        )
        return _file_response(
            out_path,
            f"{stem}_flattened.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/crop")
async def api_crop(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    mode: str = Form("auto_trim"),
    top: float = Form(0.0),
    right: float = Form(0.0),
    bottom: float = Form(0.0),
    left: float = Form(0.0),
    unit: str = Form("pt"),
    padding: float = Form(12.0),
    pages: str = Form("all"),
    use_gpu: bool = Form(True),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_cropped.pdf")
        stats = await run_in_threadpool(
            pdf_ops_extra.crop_pdf,
            in_path,
            out_path,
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
        return _file_response(
            out_path,
            f"{stem}_cropped.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/color-transform")
async def api_color_transform(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    operation: str = Form("grayscale"),
    method: str = Form("auto"),
    dpi: int = Form(150),
    quality: int = Form(85),
    pages: str = Form("all"),
    use_gpu: bool = Form(True),
    job_id: str | None = Form(None),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        in_path = await _save_upload(file, workdir)
        stem = Path(in_path).stem
        out_path = os.path.join(workdir, f"{stem}_{operation}.pdf")

        def _cb(cur: int, tot: int, msg: str) -> None:
            progress.set_progress(job_id, cur, tot, msg)

        stats = await run_in_threadpool(
            pdf_ops_extra.color_transform_pdf,
            in_path,
            out_path,
            operation=operation,
            method=method,
            dpi=dpi,
            quality=quality,
            pages=pages,
            use_gpu=use_gpu,
            progress_cb=_cb if job_id else None,
        )
        progress.set_progress(job_id, 1, 1, "Color transform complete", done=True)
        return _file_response(
            out_path,
            f"{stem}_{operation}.pdf",
            "application/pdf",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/batch")
async def api_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    operation: str = Form("compress"),
    params_json: str = Form("{}"),
    use_gpu: bool = Form(True),
    job_id: str | None = Form(None),
) -> FileResponse:
    workdir = tempfile.mkdtemp(prefix="localpdf_")
    try:
        try:
            params = json.loads(params_json or "{}")
            if not isinstance(params, dict):
                raise ValueError("params_json must be a JSON object.")
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid params_json: {exc}") from exc

        in_paths = [await _save_upload(f, workdir, f"file_{i}.pdf") for i, f in enumerate(files)]
        out_zip = os.path.join(workdir, f"batch_{operation}.zip")

        def _cb(cur: int, tot: int, msg: str) -> None:
            progress.set_progress(job_id, cur, tot, msg)

        stats = await run_in_threadpool(
            pdf_ops_extra.batch_process_pdfs,
            in_paths,
            out_zip,
            operation=operation,
            params=params,
            use_gpu=use_gpu,
            progress_cb=_cb if job_id else None,
        )
        progress.set_progress(job_id, 1, 1, "Batch processing complete", done=True)
        return _file_response(
            out_zip,
            f"localpdf_batch_{operation}.zip",
            "application/zip",
            stats,
            workdir,
            background_tasks,
        )
    except ValueError as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        progress.set_progress(job_id, 1, 1, str(exc), phase="error", done=True)
        _cleanup_dir(workdir)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/mcp/info")
def api_mcp_info(request: Request) -> dict[str, Any]:
    base_url = str(request.base_url).rstrip("/")
    return mcp_server.get_mcp_catalog(base_url=base_url, project_dir=BASE_DIR)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


mcp_server.mount_mcp(app, path="/mcp")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
