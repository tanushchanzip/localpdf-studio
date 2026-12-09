"""GPU acceleration helpers (CUDA ONNX Runtime + OpenCL OpenCV) with safe CPU fallbacks."""

from __future__ import annotations

import threading
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort

_INIT_LOCK = threading.Lock()
_OCR_LOCK = threading.Lock()
_LAYOUT_LOCK = threading.Lock()

_RUNTIME_READY = False
_GPU_INFO: dict[str, Any] = {
    "cuda_available": False,
    "opencl_available": False,
    "gpu_name": "CPU",
    "ort_providers": [],
}

_OCR_CACHE: dict[bool, Any] = {}
_LAYOUT_READY_GPU: bool | None = None


def init_gpu_runtime() -> dict[str, Any]:
    """Preload CUDA/cuDNN DLLs (if present), enable OpenCL, and cache hardware capabilities."""
    global _RUNTIME_READY
    if _RUNTIME_READY:
        return dict(_GPU_INFO)

    with _INIT_LOCK:
        if _RUNTIME_READY:
            return dict(_GPU_INFO)

        if hasattr(ort, "set_default_logger_severity"):
            try:
                ort.set_default_logger_severity(3)
            except Exception:
                pass

        if hasattr(ort, "preload_dlls"):
            try:
                ort.preload_dlls()
            except Exception:
                pass

        providers = ort.get_available_providers()
        cuda_ok = "CUDAExecutionProvider" in providers

        opencl_ok = False
        gpu_name = "CPU"
        if cv2.ocl.haveOpenCL():
            try:
                cv2.ocl.setUseOpenCL(True)
                opencl_ok = cv2.ocl.useOpenCL()
                if opencl_ok:
                    dev = cv2.ocl.Device.getDefault()
                    dev_name = (dev.name() or "").strip()
                    if dev_name:
                        gpu_name = dev_name
            except Exception:
                opencl_ok = False

        if cuda_ok and gpu_name == "CPU":
            gpu_name = "NVIDIA CUDA GPU"

        _GPU_INFO.update(
            {
                "cuda_available": cuda_ok,
                "opencl_available": opencl_ok,
                "gpu_name": gpu_name,
                "ort_providers": providers,
            }
        )
        _RUNTIME_READY = True
        return dict(_GPU_INFO)


def get_gpu_info() -> dict[str, Any]:
    """Return current GPU acceleration capabilities."""
    return init_gpu_runtime()


def get_ocr_engine(use_gpu: bool = True) -> tuple[Any, str]:
    """Return a cached RapidOCR engine and the active execution provider name."""
    info = init_gpu_runtime()
    want_cuda = bool(use_gpu and info["cuda_available"])

    if want_cuda in _OCR_CACHE:
        engine = _OCR_CACHE[want_cuda]
        provider = engine.text_det.infer.session.get_providers()[0]
        return engine, provider

    with _OCR_LOCK:
        if want_cuda not in _OCR_CACHE:
            from rapidocr_onnxruntime import RapidOCR

            engine = RapidOCR(
                det_use_cuda=want_cuda,
                cls_use_cuda=want_cuda,
                rec_use_cuda=want_cuda,
            )
            _OCR_CACHE[want_cuda] = engine

    engine = _OCR_CACHE[want_cuda]
    provider = engine.text_det.infer.session.get_providers()[0]
    return engine, provider


def activate_layout_model(use_gpu: bool = True) -> bool:
    """Activate PyMuPDF Layout's ONNX model on CUDA GPU (when available) or CPU."""
    global _LAYOUT_READY_GPU
    info = init_gpu_runtime()
    want_gpu = bool(use_gpu and info["cuda_available"])

    if _LAYOUT_READY_GPU == want_gpu:
        return want_gpu

    with _LAYOUT_LOCK:
        if _LAYOUT_READY_GPU == want_gpu:
            return want_gpu
        import pymupdf
        from pymupdf.layout import DocumentLayoutAnalyzer

        model = DocumentLayoutAnalyzer.get_model(use_gpu=want_gpu)

        def _get_layout(*args: Any, **kwargs: Any) -> Any:
            return model.predict(*args, **kwargs)

        pymupdf._get_layout = _get_layout
        _LAYOUT_READY_GPU = want_gpu
    return want_gpu


def gpu_resize_jpeg(
    img_bytes: bytes,
    target_w: int,
    target_h: int,
    quality: int = 75,
    grayscale: bool = False,
    use_gpu: bool = True,
) -> bytes | None:
    """Decode, optionally grayscale, resize via OpenCV OpenCL UMat on GPU, and encode as JPEG."""
    info = init_gpu_runtime()
    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if decoded is None:
        return None

    use_umat = bool(use_gpu and info["opencl_available"])
    mat: Any = cv2.UMat(decoded) if use_umat else decoded

    if grayscale:
        mat = cv2.cvtColor(mat, cv2.COLOR_BGR2GRAY)

    h, w = decoded.shape[:2]
    if target_w < w or target_h < h:
        interp = cv2.INTER_AREA
    else:
        interp = cv2.INTER_LINEAR

    if target_w != w or target_h != h:
        mat = cv2.resize(mat, (max(1, target_w), max(1, target_h)), interpolation=interp)

    out_np = mat.get() if isinstance(mat, cv2.UMat) else mat
    ok, encoded = cv2.imencode(".jpg", out_np, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        return None
    return encoded.tobytes()
