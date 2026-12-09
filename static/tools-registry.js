/* Tool Catalog, Categories, Option Schemas, and FormData Serialization (Existing 14 + #10 New Tools) */
(function (global) {
  "use strict";

  const TOOL_CATEGORIES = [
    { id: "optimize", label: "OPTIMIZE" },
    { id: "ocr-markitdown", label: "OCR & MARKITDOWN" },
    { id: "organize-edit", label: "ORGANIZE & EDIT" },
    { id: "security-redact", label: "SECURITY & REDACT" },
    { id: "compare-inspect", label: "COMPARE & INSPECT" },
  ];

  const TOOLS = [
    {
      id: "compress",
      category: "optimize",
      code: "CMP",
      title: "Compress PDF",
      desc: "Shrink PDF file size with GPU OpenCL image downsampling and stream packing.",
      tag: "GPU OpenCL",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/compress",
      btnText: "Compress PDF",
      hasProgress: true,
    },
    {
      id: "color-transform",
      category: "optimize",
      code: "CLR",
      title: "Grayscale / Dark Invert",
      desc: "Convert PDF to grayscale, dark-mode invert, or CLAHE high-contrast via OpenCL.",
      tag: "GPU OpenCL",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/color-transform",
      btnText: "Apply Color Transform",
      hasProgress: true,
    },
    {
      id: "batch",
      category: "optimize",
      code: "BAT",
      title: "Batch Process (ZIP)",
      desc: "Run compress, OCR, MarkItDown, flatten, sanitize, crop, or repair across many PDFs.",
      tag: "Batch ZIP",
      accept: ".pdf",
      multiple: true,
      minFiles: 1,
      endpoint: "/api/batch",
      btnText: "Run Batch Queue",
      hasProgress: true,
    },
    {
      id: "ocr-pdf",
      category: "ocr-markitdown",
      code: "OCR",
      title: "OCR PDF (Searchable)",
      desc: "Embed searchable text layer into scanned PDFs using CUDA GPU RapidOCR.",
      tag: "CUDA GPU",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/ocr-pdf",
      btnText: "Run GPU OCR",
      hasProgress: true,
    },
    {
      id: "markitdown",
      category: "ocr-markitdown",
      code: "MD",
      title: "MarkItDown + OCR",
      desc: "Convert PDF, scans, images, or Office/HTML docs to Markdown with token counts.",
      tag: "MarkItDown+GPU",
      accept: ".pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.docx,.pptx,.xlsx,.html,.htm,.csv,.json,.xml,.txt",
      multiple: false,
      endpoint: "/api/markitdown",
      btnText: "Convert to Markdown",
      hasProgress: true,
    },
    {
      id: "extract-text",
      category: "ocr-markitdown",
      code: "TXT",
      title: "Extract Text",
      desc: "Extract embedded text stream per page into .txt or .md buffer.",
      tag: "PyMuPDF",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/extract-text",
      btnText: "Extract Text",
      hasProgress: false,
    },
    {
      id: "merge",
      category: "organize-edit",
      code: "MRG",
      title: "Merge PDF",
      desc: "Combine multiple PDF documents into one ordered PDF.",
      tag: "PyMuPDF",
      accept: ".pdf",
      multiple: true,
      minFiles: 2,
      endpoint: "/api/merge",
      btnText: "Merge PDFs",
      hasProgress: false,
    },
    {
      id: "split",
      category: "organize-edit",
      code: "SPL",
      title: "Split PDF",
      desc: "Extract page ranges, split every N pages, or export individual pages.",
      tag: "PyMuPDF",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/split",
      btnText: "Split PDF",
      hasProgress: false,
    },
    {
      id: "organize",
      category: "organize-edit",
      code: "ORG",
      title: "Organize Pages",
      desc: "Reorder, rotate, and delete PDF pages interactively in the grid.",
      tag: "Visual Grid",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/organize",
      btnText: "Save Organized PDF",
      hasProgress: false,
    },
    {
      id: "rotate",
      category: "organize-edit",
      code: "ROT",
      title: "Rotate PDF",
      desc: "Rotate all or selected pages by 90, 180, or 270 degrees.",
      tag: "PyMuPDF",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/rotate",
      btnText: "Rotate PDF",
      hasProgress: false,
    },
    {
      id: "crop",
      category: "organize-edit",
      code: "CRP",
      title: "Crop & Trim Margins",
      desc: "Auto-trim whitespace borders or inset custom page margins.",
      tag: "OpenCL+Vector",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/crop",
      btnText: "Crop PDF",
      hasProgress: false,
    },
    {
      id: "flatten",
      category: "organize-edit",
      code: "FLT",
      title: "Flatten Forms & Annots",
      desc: "Bake AcroForm widgets and annotations into static PDF content (or rasterize).",
      tag: "PyMuPDF",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/flatten",
      btnText: "Flatten PDF",
      hasProgress: false,
    },
    {
      id: "pdf-to-images",
      category: "organize-edit",
      code: "IMG",
      title: "PDF to JPG / PNG",
      desc: "Rasterize PDF pages to high-DPI JPG or PNG images.",
      tag: "Raster",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/pdf-to-images",
      btnText: "Render Images",
      hasProgress: false,
    },
    {
      id: "images-to-pdf",
      category: "organize-edit",
      code: "I2P",
      title: "Images to PDF",
      desc: "Pack JPG, PNG, WebP, or TIFF images into a single PDF.",
      tag: "GPU OpenCL",
      accept: "image/*",
      multiple: true,
      minFiles: 1,
      endpoint: "/api/images-to-pdf",
      btnText: "Build PDF",
      hasProgress: false,
    },
    {
      id: "redact",
      category: "security-redact",
      code: "RDT",
      title: "Redact PII & Patterns",
      desc: "Permanently scrub keywords, regex matches, or PII presets (email, SSN, phone, card).",
      tag: "True Redact",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/redact",
      btnText: "Apply Redactions",
      hasProgress: false,
    },
    {
      id: "sanitize",
      category: "security-redact",
      code: "SAN",
      title: "Sanitize & Edit Metadata",
      desc: "Strip metadata, XMP, JS, embedded files, annotations, or update document tags.",
      tag: "Security",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/sanitize",
      btnText: "Sanitize PDF",
      hasProgress: false,
    },
    {
      id: "protect",
      category: "security-redact",
      code: "ENC",
      title: "Protect PDF",
      desc: "Encrypt PDF with AES-256 open and owner passwords.",
      tag: "AES-256",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/protect",
      btnText: "Encrypt PDF",
      hasProgress: false,
    },
    {
      id: "unlock",
      category: "security-redact",
      code: "DEC",
      title: "Unlock PDF",
      desc: "Decrypt a password-protected PDF when you know the password.",
      tag: "Decrypt",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/unlock",
      btnText: "Decrypt PDF",
      hasProgress: false,
    },
    {
      id: "watermark",
      category: "security-redact",
      code: "WMK",
      title: "Add Watermark",
      desc: "Stamp configurable diagonal, header, or footer text watermark.",
      tag: "Overlay",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/watermark",
      btnText: "Apply Watermark",
      hasProgress: false,
    },
    {
      id: "page-numbers",
      category: "security-redact",
      code: "NUM",
      title: "Page Numbers",
      desc: "Stamp formatted page numbers in header or footer slots.",
      tag: "Pagination",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/page-numbers",
      btnText: "Stamp Numbers",
      hasProgress: false,
    },
    {
      id: "compare",
      category: "compare-inspect",
      code: "DIF",
      title: "Compare PDFs (Diff)",
      desc: "Compare two PDFs side-by-side with line diffs and OpenCL visual pixel overlays.",
      tag: "GPU OpenCL",
      accept: ".pdf",
      multiple: false,
      isCompare: true,
      endpoint: "/api/compare",
      btnText: "Compare PDFs",
      hasProgress: true,
    },
    {
      id: "inspect-doc",
      category: "compare-inspect",
      code: "INS",
      title: "Deep Inspect PDF",
      desc: "Inspect metadata, permissions, risk flags, fonts, embedded files, and outline.",
      tag: "Metadata",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/inspect-deep",
      btnText: "Deep Inspect",
      hasProgress: false,
      isJsonAction: true,
    },
    {
      id: "bookmarks",
      category: "compare-inspect",
      code: "TOC",
      title: "Bookmarks / Outline",
      desc: "Extract PDF table of contents / bookmarks to JSON or Markdown outline.",
      tag: "Outline",
      accept: ".pdf",
      multiple: false,
      endpoint: "/api/bookmarks",
      btnText: "Export Bookmarks",
      hasProgress: false,
    },
  ];

  function gpuCheckboxHtml(id, label, gpuInfo) {
    const available = !!(gpuInfo && (gpuInfo.cuda_available || gpuInfo.opencl_available));
    const hw = available ? gpuInfo.gpu_name : "CPU fallback";
    return `
      <label class="checkbox-row">
        <input id="${id}" type="checkbox" ${available ? "checked" : ""} />
        <span>${label} <span class="mono-dim">(${hw})</span></span>
      </label>
    `;
  }

  function renderToolOptions(toolId, container, gpuInfo) {
    container.innerHTML = "";
    if (toolId === "compress") {
      container.innerHTML = `
        <div class="opt-group">
          <label>Compression Preset</label>
          <div class="preset-list" id="compressPresets">
            <div class="preset-card" data-level="extreme">
              <strong>Extreme (72 DPI)</strong>
              <span>Smallest size, lower image fidelity</span>
            </div>
            <div class="preset-card" data-level="high">
              <strong>High (96 DPI)</strong>
              <span>Ideal for scans &amp; email attachments</span>
            </div>
            <div class="preset-card selected" data-level="medium">
              <strong>Recommended (144 DPI)</strong>
              <span>Balanced size reduction &amp; crisp text</span>
            </div>
            <div class="preset-card" data-level="low">
              <strong>Low (200 DPI)</strong>
              <span>High fidelity, light optimization</span>
            </div>
            <div class="preset-card" data-level="lossless">
              <strong>Lossless Packing</strong>
              <span>No image re-encoding, font &amp; stream pack</span>
            </div>
            <div class="preset-card" data-level="custom">
              <strong>Custom DPI &amp; Quality</strong>
              <span>Exact target DPI and JPEG quality</span>
            </div>
          </div>
          <input type="hidden" id="optLevel" value="medium" />
        </div>
        <div id="customCompressOpts" class="opt-row hidden">
          <div class="opt-group">
            <label for="optDpi">Target DPI</label>
            <input id="optDpi" type="number" min="36" max="600" value="144" />
          </div>
          <div class="opt-group">
            <label for="optQuality">JPEG Quality</label>
            <input id="optQuality" type="number" min="10" max="100" value="70" />
          </div>
        </div>
        <label class="checkbox-row">
          <input id="optGrayscale" type="checkbox" /> <span>Convert images to grayscale</span>
        </label>
        <label class="checkbox-row">
          <input id="optSubsetFonts" type="checkbox" checked /> <span>Subset embedded fonts</span>
        </label>
        ${gpuCheckboxHtml("optUseGpu", "GPU OpenCL downsampling", gpuInfo)}
      `;
      const presets = container.querySelectorAll(".preset-card");
      const levelInput = document.getElementById("optLevel");
      const customBox = document.getElementById("customCompressOpts");
      presets.forEach((p) => {
        p.addEventListener("click", () => {
          presets.forEach((x) => x.classList.remove("selected"));
          p.classList.add("selected");
          levelInput.value = p.dataset.level;
          customBox.classList.toggle("hidden", p.dataset.level !== "custom");
        });
      });
    } else if (toolId === "color-transform") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optColorOp">Color Operation</label>
          <select id="optColorOp">
            <option value="grayscale">Grayscale (Print / Ink Saver)</option>
            <option value="invert">Dark Mode Invert</option>
            <option value="high_contrast">High Contrast (CLAHE)</option>
          </select>
        </div>
        <div class="opt-group">
          <label for="optColorMethod">Pipeline Method</label>
          <select id="optColorMethod">
            <option value="auto">Auto (Vector + OpenCL)</option>
            <option value="raster_gpu">Rasterize Pages via OpenCL</option>
            <option value="images_only">Embedded Images Only</option>
          </select>
        </div>
        <div class="opt-row">
          <div class="opt-group">
            <label for="optColorDpi">Render DPI</label>
            <input id="optColorDpi" type="number" min="72" max="400" value="150" />
          </div>
          <div class="opt-group">
            <label for="optColorQuality">JPEG Quality</label>
            <input id="optColorQuality" type="number" min="20" max="100" value="85" />
          </div>
        </div>
        <div class="opt-group">
          <label for="optColorPages">Pages (all, or 1-3, 5)</label>
          <input id="optColorPages" type="text" value="all" />
        </div>
        ${gpuCheckboxHtml("optUseGpu", "GPU OpenCL processing", gpuInfo)}
      `;
    } else if (toolId === "batch") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optBatchOp">Batch Operation</label>
          <select id="optBatchOp">
            <option value="compress">Compress PDF</option>
            <option value="ocr-pdf">OCR PDF (Searchable)</option>
            <option value="markitdown">MarkItDown (.md)</option>
            <option value="flatten">Flatten Forms &amp; Annots</option>
            <option value="sanitize">Sanitize / Strip Metadata</option>
            <option value="crop">Auto-Trim Margins</option>
            <option value="grayscale">Grayscale</option>
            <option value="invert">Dark Invert</option>
            <option value="high_contrast">High Contrast (CLAHE)</option>
            <option value="repair">Repair / Clean Pack</option>
          </select>
        </div>
        <div class="opt-group">
          <label for="optBatchParams">Parameters JSON (optional)</label>
          <textarea id="optBatchParams" rows="3" placeholder='{"level": "medium"}'>{}</textarea>
        </div>
        ${gpuCheckboxHtml("optUseGpu", "GPU acceleration (CUDA / OpenCL)", gpuInfo)}
      `;
    } else if (toolId === "ocr-pdf") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optOcrMode">OCR Scope</label>
          <select id="optOcrMode">
            <option value="skip_existing">Skip pages with existing text</option>
            <option value="all">OCR every page</option>
          </select>
        </div>
        <div class="opt-group">
          <label for="optOcrDpi">Render DPI</label>
          <select id="optOcrDpi">
            <option value="150">150 DPI (Fast)</option>
            <option value="200" selected>200 DPI (Balanced)</option>
            <option value="300">300 DPI (High Accuracy)</option>
          </select>
        </div>
        ${gpuCheckboxHtml("optUseGpu", "CUDA GPU acceleration", gpuInfo)}
      `;
    } else if (toolId === "markitdown") {
      const gpuName = gpuInfo && gpuInfo.gpu_name ? gpuInfo.gpu_name : "GPU";
      container.innerHTML = `
        <div class="opt-group">
          <label for="optMdEngine">Conversion Engine</label>
          <select id="optMdEngine">
            <option value="auto">Smart: MarkItDown (CPU text) + GPU OCR (scans)</option>
            <option value="pymupdf_gpu">PyMuPDF Layout (CUDA GPU) + GPU OCR</option>
            <option value="ocr_only">Force GPU OCR to Markdown (CUDA)</option>
            <option value="markitdown">Microsoft MarkItDown Pure (CPU only)</option>
          </select>
        </div>
        <div class="opt-group" id="mdDpiGroup">
          <label for="optMdDpi">OCR DPI (scanned pages / images)</label>
          <select id="optMdDpi">
            <option value="150">150 DPI (Fast)</option>
            <option value="200" selected>200 DPI (Balanced)</option>
            <option value="300">300 DPI (High Accuracy)</option>
          </select>
        </div>
        ${gpuCheckboxHtml("optUseGpu", "CUDA GPU acceleration", gpuInfo)}
        <div id="mdCpuOnlyNote" class="inline-info-note hidden">
          Microsoft MarkItDown (Pure) parses embedded text on CPU only. Use PyMuPDF Layout (CUDA GPU) or Smart/OCR to accelerate on ${gpuName}.
        </div>
      `;
      const mdEngSel = document.getElementById("optMdEngine");
      const gpuChk = document.getElementById("optUseGpu");
      const gpuLabel = gpuChk ? gpuChk.closest(".checkbox-row") : null;
      const cpuNote = document.getElementById("mdCpuOnlyNote");
      const syncMdEngineUi = () => {
        const isPureCpu = mdEngSel.value === "markitdown";
        if (gpuChk) gpuChk.disabled = isPureCpu;
        if (gpuLabel) gpuLabel.classList.toggle("is-disabled", isPureCpu);
        if (cpuNote) cpuNote.classList.toggle("hidden", !isPureCpu);
      };
      mdEngSel.addEventListener("change", syncMdEngineUi);
      syncMdEngineUi();
    } else if (toolId === "extract-text") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optTxtFmt">Output Format</label>
          <select id="optTxtFmt">
            <option value="txt">Plain Text (.txt)</option>
            <option value="md">Markdown (.md)</option>
          </select>
        </div>
      `;
    } else if (toolId === "merge") {
      container.innerHTML = `
        <p class="mono-dim" style="margin:0;line-height:1.5">
          Stage 2+ PDF files and reorder them using Up/Down controls in the Input Queue table.
        </p>
      `;
    } else if (toolId === "split") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optSplitMode">Split Mode</label>
          <select id="optSplitMode">
            <option value="ranges">Extract Page Ranges</option>
            <option value="every_n">Split Every N Pages (ZIP)</option>
            <option value="all">Extract Every Page (ZIP)</option>
          </select>
        </div>
        <div class="opt-group" id="splitRangesGroup">
          <label for="optRanges">Page Ranges (e.g. 1-3, 5, 8-end)</label>
          <input id="optRanges" type="text" value="1-end" />
        </div>
        <div class="opt-group hidden" id="splitEveryNGroup">
          <label for="optEveryN">Pages per Chunk</label>
          <input id="optEveryN" type="number" min="1" value="2" />
        </div>
        <label class="checkbox-row" id="splitMergeGroup">
          <input id="optMergeRanges" type="checkbox" checked /> <span>Merge extracted ranges into one PDF</span>
        </label>
      `;
      const modeSel = document.getElementById("optSplitMode");
      modeSel.onchange = () => {
        const m = modeSel.value;
        document.getElementById("splitRangesGroup").classList.toggle("hidden", m !== "ranges");
        document.getElementById("splitMergeGroup").classList.toggle("hidden", m !== "ranges");
        document.getElementById("splitEveryNGroup").classList.toggle("hidden", m !== "every_n");
      };
    } else if (toolId === "organize") {
      container.innerHTML = `
        <p class="mono-dim" style="margin:0;line-height:1.5">
          Drag thumbnails in the Page Organizer Grid to reorder, click Rotate (+90 deg), or Delete pages.
        </p>
      `;
    } else if (toolId === "rotate") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optAngle">Rotation Angle</label>
          <select id="optAngle">
            <option value="90">90 deg Clockwise</option>
            <option value="180">180 deg</option>
            <option value="270">270 deg (90 deg CCW)</option>
          </select>
        </div>
        <div class="opt-group">
          <label for="optPages">Target Pages (all, or 1-3, 5)</label>
          <input id="optPages" type="text" value="all" />
        </div>
      `;
    } else if (toolId === "crop") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optCropMode">Crop Mode</label>
          <select id="optCropMode">
            <option value="auto_trim">Auto-Trim Whitespace Margins</option>
            <option value="margins">Inset Explicit Margins</option>
          </select>
        </div>
        <div class="opt-group" id="cropPaddingGroup">
          <label for="optCropPadding">Auto-Trim Padding (pt)</label>
          <input id="optCropPadding" type="number" min="0" max="144" step="1" value="12" />
        </div>
        <div id="cropMarginsGroup" class="hidden">
          <div class="opt-row">
            <div class="opt-group"><label for="optCropTop">Top</label><input id="optCropTop" type="number" min="0" value="20" /></div>
            <div class="opt-group"><label for="optCropRight">Right</label><input id="optCropRight" type="number" min="0" value="20" /></div>
          </div>
          <div class="opt-row">
            <div class="opt-group"><label for="optCropBottom">Bottom</label><input id="optCropBottom" type="number" min="0" value="20" /></div>
            <div class="opt-group"><label for="optCropLeft">Left</label><input id="optCropLeft" type="number" min="0" value="20" /></div>
          </div>
          <div class="opt-group">
            <label for="optCropUnit">Margin Unit</label>
            <select id="optCropUnit">
              <option value="pt">Points (pt)</option>
              <option value="pct">Percentage (%)</option>
            </select>
          </div>
        </div>
        <div class="opt-group">
          <label for="optCropPages">Pages (all, or 1-3)</label>
          <input id="optCropPages" type="text" value="all" />
        </div>
        ${gpuCheckboxHtml("optUseGpu", "OpenCL scan bbox fallback", gpuInfo)}
      `;
      const modeSel = document.getElementById("optCropMode");
      modeSel.onchange = () => {
        const isAuto = modeSel.value === "auto_trim";
        document.getElementById("cropPaddingGroup").classList.toggle("hidden", !isAuto);
        document.getElementById("cropMarginsGroup").classList.toggle("hidden", isAuto);
      };
    } else if (toolId === "flatten") {
      container.innerHTML = `
        <label class="checkbox-row">
          <input id="optFlatForms" type="checkbox" checked /> <span>Bake AcroForm fields (widgets)</span>
        </label>
        <label class="checkbox-row">
          <input id="optFlatAnnots" type="checkbox" checked /> <span>Bake annotations &amp; markups</span>
        </label>
        <label class="checkbox-row">
          <input id="optFlatRaster" type="checkbox" /> <span>Full rasterize to non-editable pages</span>
        </label>
        <div class="opt-group hidden" id="flatDpiGroup">
          <label for="optFlatDpi">Rasterize DPI</label>
          <input id="optFlatDpi" type="number" min="72" max="400" value="150" />
        </div>
      `;
      const rChk = document.getElementById("optFlatRaster");
      rChk.onchange = () => {
        document.getElementById("flatDpiGroup").classList.toggle("hidden", !rChk.checked);
      };
    } else if (toolId === "pdf-to-images") {
      container.innerHTML = `
        <div class="opt-row">
          <div class="opt-group">
            <label for="optImgFmt">Format</label>
            <select id="optImgFmt">
              <option value="jpg">JPG</option>
              <option value="png">PNG</option>
            </select>
          </div>
          <div class="opt-group">
            <label for="optImgDpi">DPI</label>
            <input id="optImgDpi" type="number" min="36" max="600" value="150" />
          </div>
        </div>
        <div class="opt-group">
          <label for="optImgPages">Pages (all, or 1-5)</label>
          <input id="optImgPages" type="text" value="all" />
        </div>
      `;
    } else if (toolId === "images-to-pdf") {
      container.innerHTML = `
        <div class="opt-row">
          <div class="opt-group">
            <label for="optPageSize">Page Size</label>
            <select id="optPageSize">
              <option value="fit">Fit to Image</option>
              <option value="a4">A4</option>
              <option value="letter">US Letter</option>
            </select>
          </div>
          <div class="opt-group">
            <label for="optMargin">Margin (pt)</label>
            <input id="optMargin" type="number" min="0" max="100" value="0" />
          </div>
        </div>
        ${gpuCheckboxHtml("optUseGpu", "GPU OpenCL image prep", gpuInfo)}
      `;
    } else if (toolId === "redact") {
      container.innerHTML = `
        <div class="opt-group">
          <label>PII Auto-Detection Presets</label>
          <div class="pii-grid" id="redactPresetsGrid">
            <label class="checkbox-row"><input type="checkbox" value="email" /> <span>Emails</span></label>
            <label class="checkbox-row"><input type="checkbox" value="phone" /> <span>Phones</span></label>
            <label class="checkbox-row"><input type="checkbox" value="ssn" /> <span>SSN</span></label>
            <label class="checkbox-row"><input type="checkbox" value="credit_card" /> <span>Credit Cards</span></label>
            <label class="checkbox-row"><input type="checkbox" value="ipv4" /> <span>IPv4 Addrs</span></label>
            <label class="checkbox-row"><input type="checkbox" value="date" /> <span>Dates</span></label>
          </div>
        </div>
        <div class="opt-group">
          <label for="optRedactKeywords">Keywords / Phrases (comma or newline)</label>
          <textarea id="optRedactKeywords" rows="2" placeholder="Confidential, John Doe, Account #123"></textarea>
        </div>
        <div class="opt-group">
          <label for="optRedactRegex">Regex Patterns (one per line)</label>
          <textarea id="optRedactRegex" rows="2" placeholder="INV-\\d{4,8}"></textarea>
        </div>
        <div class="opt-row">
          <div class="opt-group">
            <label for="optRedactRepl">Replacement Text</label>
            <input id="optRedactRepl" type="text" placeholder="Blank box" />
          </div>
          <div class="opt-group">
            <label for="optRedactColor">Fill Color</label>
            <input id="optRedactColor" type="text" value="#000000" />
          </div>
        </div>
        <div class="opt-group">
          <label for="optRedactPages">Pages (all, or 1-3)</label>
          <input id="optRedactPages" type="text" value="all" />
        </div>
        <label class="checkbox-row"><input id="optRedactCase" type="checkbox" /> <span>Case-sensitive matching</span></label>
        <label class="checkbox-row"><input id="optRedactBake" type="checkbox" checked /> <span>Bake form values before redacting</span></label>
        <label class="checkbox-row"><input id="optRedactScrub" type="checkbox" /> <span>Scrub PDF metadata after redaction</span></label>
      `;
    } else if (toolId === "sanitize") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optSanMode">Sanitization Mode</label>
          <select id="optSanMode">
            <option value="strip_all">Strip All Selected Vectors</option>
            <option value="metadata_only">Metadata &amp; XMP Only</option>
            <option value="edit_metadata">Edit / Overwrite Metadata</option>
          </select>
        </div>
        <div id="sanStripGroup" class="options-container">
          <label class="checkbox-row"><input id="optSanMeta" type="checkbox" checked /> <span>Strip Info Dictionary metadata</span></label>
          <label class="checkbox-row"><input id="optSanXmp" type="checkbox" checked /> <span>Strip XMP XML stream</span></label>
          <label class="checkbox-row"><input id="optSanJs" type="checkbox" checked /> <span>Remove embedded JavaScript</span></label>
          <label class="checkbox-row"><input id="optSanEmb" type="checkbox" checked /> <span>Remove embedded attachments</span></label>
          <label class="checkbox-row"><input id="optSanAnnot" type="checkbox" /> <span>Remove annotations</span></label>
          <label class="checkbox-row"><input id="optSanLinks" type="checkbox" /> <span>Remove hyperlinks</span></label>
          <label class="checkbox-row"><input id="optSanHidden" type="checkbox" /> <span>Remove hidden/invisible text</span></label>
        </div>
        <div id="sanEditGroup" class="options-container hidden">
          <div class="opt-group"><label for="optSanTitle">Title</label><input id="optSanTitle" type="text" placeholder="Document Title" /></div>
          <div class="opt-group"><label for="optSanAuthor">Author</label><input id="optSanAuthor" type="text" placeholder="Author Name" /></div>
          <div class="opt-group"><label for="optSanSubject">Subject</label><input id="optSanSubject" type="text" placeholder="Subject" /></div>
          <div class="opt-group"><label for="optSanKeywords">Keywords</label><input id="optSanKeywords" type="text" placeholder="tag1, tag2" /></div>
        </div>
      `;
      const modeSel = document.getElementById("optSanMode");
      modeSel.onchange = () => {
        const isEdit = modeSel.value === "edit_metadata";
        document.getElementById("sanStripGroup").classList.toggle("hidden", isEdit);
        document.getElementById("sanEditGroup").classList.toggle("hidden", !isEdit);
      };
    } else if (toolId === "protect") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optPassword">Open Password</label>
          <input id="optPassword" type="password" placeholder="Enter open password" />
        </div>
        <div class="opt-group">
          <label for="optOwnerPassword">Owner Password (optional)</label>
          <input id="optOwnerPassword" type="password" placeholder="Defaults to open password" />
        </div>
      `;
    } else if (toolId === "unlock") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optUnlockPassword">Current PDF Password</label>
          <input id="optUnlockPassword" type="password" placeholder="Enter password to strip" />
        </div>
      `;
    } else if (toolId === "watermark") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optWmText">Watermark Text</label>
          <input id="optWmText" type="text" value="CONFIDENTIAL" />
        </div>
        <div class="opt-row">
          <div class="opt-group">
            <label for="optWmOpacity">Opacity (0.05-1)</label>
            <input id="optWmOpacity" type="number" step="0.05" min="0.05" max="1" value="0.25" />
          </div>
          <div class="opt-group">
            <label for="optWmAngle">Angle (deg)</label>
            <input id="optWmAngle" type="number" min="-180" max="180" value="45" />
          </div>
        </div>
        <div class="opt-row">
          <div class="opt-group">
            <label for="optWmSize">Font Size</label>
            <input id="optWmSize" type="number" min="8" max="180" value="48" />
          </div>
          <div class="opt-group">
            <label for="optWmColor">Hex Color</label>
            <input id="optWmColor" type="text" value="#888888" />
          </div>
        </div>
        <div class="opt-group">
          <label for="optWmPos">Placement</label>
          <select id="optWmPos">
            <option value="center">Center (Diagonal)</option>
            <option value="top">Top Header</option>
            <option value="bottom">Bottom Footer</option>
          </select>
        </div>
      `;
    } else if (toolId === "page-numbers") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optNumPos">Position</label>
          <select id="optNumPos">
            <option value="bottom-center">Bottom Center</option>
            <option value="bottom-right">Bottom Right</option>
            <option value="bottom-left">Bottom Left</option>
            <option value="top-center">Top Center</option>
            <option value="top-right">Top Right</option>
            <option value="top-left">Top Left</option>
          </select>
        </div>
        <div class="opt-row">
          <div class="opt-group">
            <label for="optNumStart">Start Number</label>
            <input id="optNumStart" type="number" min="1" value="1" />
          </div>
          <div class="opt-group">
            <label for="optNumSize">Font Size</label>
            <input id="optNumSize" type="number" min="6" max="48" value="11" />
          </div>
        </div>
        <div class="opt-group">
          <label for="optNumFmt">Format ({n}, {total})</label>
          <input id="optNumFmt" type="text" value="{n} / {total}" />
        </div>
      `;
    } else if (toolId === "compare") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optCmpMode">Output Mode</label>
          <select id="optCmpMode">
            <option value="json">Interactive IDE Diff View (Text + Visual)</option>
            <option value="pdf">Export Visual Diff Report (.pdf)</option>
            <option value="md">Export Markdown Diff (.md)</option>
          </select>
        </div>
        <div class="opt-group">
          <label for="optCmpDpi">Visual Comparison DPI</label>
          <select id="optCmpDpi">
            <option value="96">96 DPI (Fast)</option>
            <option value="120" selected>120 DPI (Balanced)</option>
            <option value="180">180 DPI (High Detail)</option>
          </select>
        </div>
        <label class="checkbox-row"><input id="optCmpVisual" type="checkbox" checked /> <span>Generate pixel diff overlays</span></label>
        ${gpuCheckboxHtml("optUseGpu", "GPU OpenCL absdiff overlay", gpuInfo)}
      `;
    } else if (toolId === "inspect-doc") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optInspectPass">Password (if encrypted)</label>
          <input id="optInspectPass" type="password" placeholder="Optional password" />
        </div>
        <p class="mono-dim" style="margin:0;line-height:1.5">
          Extracts full metadata, permissions, XMP, JS/form risk flags, fonts, embedded files, and outline.
        </p>
      `;
    } else if (toolId === "bookmarks") {
      container.innerHTML = `
        <div class="opt-group">
          <label for="optBmFmt">Export Format</label>
          <select id="optBmFmt">
            <option value="json">JSON Outline (.json)</option>
            <option value="md">Markdown TOC (.md)</option>
          </select>
        </div>
      `;
    }
  }

  function buildFormData(tool, selectedFiles, organizerPages, compareFiles) {
    const fd = new FormData();
    const id = tool.id;

    if (tool.isCompare) {
      if (compareFiles && compareFiles.a) fd.append("file_a", compareFiles.a);
      if (compareFiles && compareFiles.b) fd.append("file_b", compareFiles.b);
    } else if (tool.multiple) {
      selectedFiles.forEach((f) => fd.append("files", f));
    } else {
      fd.append("file", selectedFiles[0]);
    }

    if (id === "compress") {
      const lvl = document.getElementById("optLevel").value;
      fd.append("level", lvl);
      if (lvl === "custom") {
        fd.append("dpi", document.getElementById("optDpi").value);
        fd.append("quality", document.getElementById("optQuality").value);
      }
      fd.append("grayscale", document.getElementById("optGrayscale").checked ? "true" : "false");
      fd.append("subset_fonts", document.getElementById("optSubsetFonts").checked ? "true" : "false");
      fd.append("use_gpu", document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "color-transform") {
      fd.append("operation", document.getElementById("optColorOp").value);
      fd.append("method", document.getElementById("optColorMethod").value);
      fd.append("dpi", document.getElementById("optColorDpi").value);
      fd.append("quality", document.getElementById("optColorQuality").value);
      fd.append("pages", document.getElementById("optColorPages").value);
      fd.append("use_gpu", document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "batch") {
      fd.append("operation", document.getElementById("optBatchOp").value);
      fd.append("params_json", (document.getElementById("optBatchParams").value || "{}").trim() || "{}");
      fd.append("use_gpu", document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "ocr-pdf") {
      fd.append("mode", document.getElementById("optOcrMode").value);
      fd.append("dpi", document.getElementById("optOcrDpi").value);
      fd.append("use_gpu", document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "markitdown") {
      const eng = document.getElementById("optMdEngine").value;
      fd.append("engine", eng);
      fd.append("dpi", document.getElementById("optMdDpi").value);
      fd.append("use_gpu", eng !== "markitdown" && document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "extract-text") {
      fd.append("fmt", document.getElementById("optTxtFmt").value);
    } else if (id === "split") {
      fd.append("mode", document.getElementById("optSplitMode").value);
      fd.append("ranges", document.getElementById("optRanges").value);
      fd.append("every_n", document.getElementById("optEveryN").value);
      fd.append("merge_ranges", document.getElementById("optMergeRanges").checked ? "true" : "false");
    } else if (id === "organize") {
      const spec = (organizerPages || []).map((p) => ({ page: p.page, rotate: p.rotate }));
      fd.append("pages_json", JSON.stringify(spec));
    } else if (id === "rotate") {
      fd.append("angle", document.getElementById("optAngle").value);
      fd.append("pages", document.getElementById("optPages").value);
    } else if (id === "crop") {
      fd.append("mode", document.getElementById("optCropMode").value);
      fd.append("padding", document.getElementById("optCropPadding").value);
      fd.append("top", document.getElementById("optCropTop").value);
      fd.append("right", document.getElementById("optCropRight").value);
      fd.append("bottom", document.getElementById("optCropBottom").value);
      fd.append("left", document.getElementById("optCropLeft").value);
      fd.append("unit", document.getElementById("optCropUnit").value);
      fd.append("pages", document.getElementById("optCropPages").value);
      fd.append("use_gpu", document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "flatten") {
      fd.append("flatten_forms", document.getElementById("optFlatForms").checked ? "true" : "false");
      fd.append("flatten_annots", document.getElementById("optFlatAnnots").checked ? "true" : "false");
      fd.append("rasterize", document.getElementById("optFlatRaster").checked ? "true" : "false");
      fd.append("dpi", document.getElementById("optFlatDpi").value);
    } else if (id === "pdf-to-images") {
      fd.append("fmt", document.getElementById("optImgFmt").value);
      fd.append("dpi", document.getElementById("optImgDpi").value);
      fd.append("pages", document.getElementById("optImgPages").value);
    } else if (id === "images-to-pdf") {
      fd.append("page_size", document.getElementById("optPageSize").value);
      fd.append("margin", document.getElementById("optMargin").value);
      fd.append("use_gpu", document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "redact") {
      const presets = Array.from(document.querySelectorAll("#redactPresetsGrid input:checked")).map((c) => c.value);
      fd.append("presets", presets.join(","));
      fd.append("keywords", document.getElementById("optRedactKeywords").value);
      fd.append("regex_patterns", document.getElementById("optRedactRegex").value);
      fd.append("replacement_text", document.getElementById("optRedactRepl").value);
      fd.append("fill_color", document.getElementById("optRedactColor").value);
      fd.append("pages", document.getElementById("optRedactPages").value);
      fd.append("case_sensitive", document.getElementById("optRedactCase").checked ? "true" : "false");
      fd.append("bake_forms", document.getElementById("optRedactBake").checked ? "true" : "false");
      fd.append("scrub_metadata", document.getElementById("optRedactScrub").checked ? "true" : "false");
    } else if (id === "sanitize") {
      fd.append("mode", document.getElementById("optSanMode").value);
      fd.append("strip_metadata", document.getElementById("optSanMeta").checked ? "true" : "false");
      fd.append("strip_xmp", document.getElementById("optSanXmp").checked ? "true" : "false");
      fd.append("strip_js", document.getElementById("optSanJs").checked ? "true" : "false");
      fd.append("strip_embedded", document.getElementById("optSanEmb").checked ? "true" : "false");
      fd.append("strip_annotations", document.getElementById("optSanAnnot").checked ? "true" : "false");
      fd.append("strip_links", document.getElementById("optSanLinks").checked ? "true" : "false");
      fd.append("strip_hidden_text", document.getElementById("optSanHidden").checked ? "true" : "false");
      const titleEl = document.getElementById("optSanTitle");
      if (titleEl && document.getElementById("optSanMode").value === "edit_metadata") {
        fd.append("title", titleEl.value);
        fd.append("author", document.getElementById("optSanAuthor").value);
        fd.append("subject", document.getElementById("optSanSubject").value);
        fd.append("keywords", document.getElementById("optSanKeywords").value);
      }
    } else if (id === "protect") {
      fd.append("password", document.getElementById("optPassword").value);
      fd.append("owner_password", document.getElementById("optOwnerPassword").value);
    } else if (id === "unlock") {
      fd.append("password", document.getElementById("optUnlockPassword").value);
    } else if (id === "watermark") {
      fd.append("text", document.getElementById("optWmText").value);
      fd.append("opacity", document.getElementById("optWmOpacity").value);
      fd.append("angle", document.getElementById("optWmAngle").value);
      fd.append("font_size", document.getElementById("optWmSize").value);
      fd.append("color", document.getElementById("optWmColor").value);
      fd.append("position", document.getElementById("optWmPos").value);
    } else if (id === "page-numbers") {
      fd.append("position", document.getElementById("optNumPos").value);
      fd.append("start_num", document.getElementById("optNumStart").value);
      fd.append("font_size", document.getElementById("optNumSize").value);
      fd.append("fmt", document.getElementById("optNumFmt").value);
    } else if (id === "compare") {
      fd.append("mode", document.getElementById("optCmpMode").value);
      fd.append("dpi", document.getElementById("optCmpDpi").value);
      fd.append("include_visual", document.getElementById("optCmpVisual").checked ? "true" : "false");
      fd.append("use_gpu", document.getElementById("optUseGpu").checked ? "true" : "false");
    } else if (id === "inspect-doc") {
      const pw = document.getElementById("optInspectPass");
      if (pw && pw.value) fd.append("password", pw.value);
    } else if (id === "bookmarks") {
      fd.append("fmt", document.getElementById("optBmFmt").value);
    }

    return fd;
  }

  global.LocalPDF = global.LocalPDF || {};
  global.LocalPDF.Registry = {
    TOOL_CATEGORIES,
    TOOLS,
    renderToolOptions,
    buildFormData,
  };
})(window);
