# LocalPDF Studio

Offline, GPU-accelerated PDF workbench with a FastAPI web UI, optional PyWebView desktop shell, and a built-in **Model Context Protocol (MCP)** server exposing 26 PDF, OCR, and MarkItDown tools.

## Key Capabilities

- **GPU-Accelerated Processing (with CPU Fallbacks):** CUDA ONNX Runtime (`RapidOCR`) for searchable PDF OCR and OpenCL (`OpenCV`) for image downsampling and color transforms (`app/gpu_accel.py`).
- **26 MCP Tools (`app/mcp_server.py`):**
  - **System & Inspect:** `gpu_status`, `inspect_pdf`, `inspect_pdf_deep`, `export_bookmarks`
  - **Optimize & Batch:** `compress_pdf`, `repair_pdf`, `color_transform_pdf`, `batch_process_pdfs`
  - **OCR & Markdown:** `ocr_pdf`, `pdf_to_markdown` (powered by Microsoft MarkItDown + offline `tiktoken` metrics), `extract_text`
  - **Organize & Edit:** `merge_pdfs`, `split_pdf`, `organize_pdf`, `rotate_pdf`, `crop_pdf`, `flatten_pdf`, `add_page_numbers`
  - **Convert:** `pdf_to_images`, `images_to_pdf`
  - **Security & Redact:** `protect_pdf`, `unlock_pdf`, `watermark_pdf`, `redact_pdf`, `sanitize_pdf`
  - **Compare:** `compare_pdfs`
- **Three MCP Transports:** Connect AI clients over `stdio`, `streamable-http` (`/mcp`), or `sse` (`/mcp/sse`) — see [`mcp_config.example.json`](mcp_config.example.json).
- **Desktop & Web Modes (`run.py`):** Opens as a native PyWebView window when Microsoft Edge WebView2 is available, or serves a local web app (`--web`).

## Getting Started

### Prerequisites
- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (recommended) or `pip`

### Install & Launch
```powershell
git clone https://github.com/tanushchanzip/localpdf-studio.git
cd localpdf-studio

uv sync
uv run python run.py
```

### Launcher Options
```powershell
uv run python run.py --web            # Launch in browser instead of PyWebView
uv run python run.py --port 8080      # Specify preferred port (auto-falls back if busy)
uv run python run.py --mcp            # Run LocalPDF MCP server over stdio
uv run python run.py --check          # Verify /api/health and /api/system-info, then exit
```

### MCP Client Configuration
See [`mcp_config.example.json`](mcp_config.example.json) for example `localpdf-stdio`, `localpdf-http`, and `localpdf-sse` server blocks (update the `--directory` path to your local clone).

## License

[MIT](LICENSE)
