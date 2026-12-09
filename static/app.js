/* LocalPDF Studio — IDE Workbench Controller */
(function (global) {
  "use strict";

  const { TOOL_CATEGORIES, TOOLS, renderToolOptions, buildFormData } = global.LocalPDF.Registry;
  const {
    escapeHtml,
    formatBytes,
    buildLineNumbers,
    computeClientTextStats,
    renderSafeMarkdownHtml,
    computeLineDiff,
    renderDiffHtml,
    renderInspectorSidebarHtml,
    renderInspectorFullTabHtml,
    buildFallbackMcpConfigs,
    renderMcpSidebarHtml,
  } = global.LocalPDF.Views;

  /* ---------------- STATE ---------------- */
  const state = {
    theme: document.documentElement.getAttribute("data-theme") || "dark",
    activeSidebar: "explorer",
    sidebarCollapsed: false,
    propsCollapsed: false,
    consoleCollapsed: false,
    consoleFilter: "all",
    currentTool: TOOLS[0],
    selectedFiles: [],
    compareFiles: { a: null, b: null },
    activePreviewFileIdx: 0,
    organizerPages: [],
    tabs: [{ id: "tab-tool", kind: "tool", title: "Compress PDF", tag: "CMP", closable: false }],
    activeTabId: "tab-tool",
    buffers: new Map(),
    diffs: new Map(),
    jsonTabs: new Map(),
    inspectData: null,
    inspectFileName: null,
    gpuInfo: { cuda_available: false, opencl_available: false, gpu_name: "CPU", ort_providers: [] },
    mcpInfo: null,
    mcpOnline: false,
    history: [],
    logs: [],
    errorCount: 0,
    lastResultBlobUrl: null,
    lastResultMeta: null,
    activeEventSource: null,
    pdfPreviewMode: "pages",
    pdfPreviewZoom: 760,
    previewRenderToken: 0,
    collapsedCategories: new Set(),
    cmdPaletteOpen: false,
    cmdSelectedIdx: 0,
    cmdFiltered: [],
  };

  /* ---------------- DOM REFS ---------------- */
  const dom = {
    leftSidebar: document.getElementById("leftSidebar"),
    leftSidebarTitle: document.getElementById("leftSidebarTitle"),
    rightPanel: document.getElementById("rightPanel"),
    bottomConsole: document.getElementById("bottomConsole"),
    leftResizeHandle: document.getElementById("leftResizeHandle"),
    rightResizeHandle: document.getElementById("rightResizeHandle"),
    consoleResizeHandle: document.getElementById("consoleResizeHandle"),

    themeToggleBtn: document.getElementById("themeToggleBtn"),
    themeIconSun: document.getElementById("themeIconSun"),
    themeIconMoon: document.getElementById("themeIconMoon"),
    themeToggleLabel: document.getElementById("themeToggleLabel"),
    statusThemeBtn: document.getElementById("statusThemeBtn"),
    statusThemeText: document.getElementById("statusThemeText"),

    gpuPill: document.getElementById("gpuPill"),
    gpuPillText: document.getElementById("gpuPillText"),
    mcpHeaderPill: document.getElementById("mcpHeaderPill"),
    mcpHeaderText: document.getElementById("mcpHeaderText"),
    activeWorkspaceText: document.getElementById("activeWorkspaceText"),

    toolTreeFilter: document.getElementById("toolTreeFilter"),
    toolTreeContainer: document.getElementById("toolTreeContainer"),
    workspaceFileTree: document.getElementById("workspaceFileTree"),
    stagedFilesCount: document.getElementById("stagedFilesCount"),
    inspectorSidebarContent: document.getElementById("inspectorSidebarContent"),
    mcpSidebarContent: document.getElementById("mcpSidebarContent"),
    historySidebarContent: document.getElementById("historySidebarContent"),
    historyCountLabel: document.getElementById("historyCountLabel"),

    editorTabs: document.getElementById("editorTabs"),
    editorCanvas: document.getElementById("editorCanvas"),
    fileInput: document.getElementById("fileInput"),
    fileInputB: document.getElementById("fileInputB"),
    openFileBtn: document.getElementById("openFileBtn"),
    addMoreBtn: document.getElementById("addMoreBtn"),
    clearFilesBtn: document.getElementById("clearFilesBtn"),
    stagedFilesStrip: document.getElementById("stagedFilesStrip"),

    tabPanelTool: document.getElementById("tabPanelTool"),
    tabPanelBuffer: document.getElementById("tabPanelBuffer"),
    tabPanelDiff: document.getElementById("tabPanelDiff"),
    tabPanelJson: document.getElementById("tabPanelJson"),
    tabPanelInspect: document.getElementById("tabPanelInspect"),

    emptyWorkspaceState: document.getElementById("emptyWorkspaceState"),
    dropzone: document.getElementById("dropzone"),
    emptyAcceptTag: document.getElementById("emptyAcceptTag"),
    emptyToolName: document.getElementById("emptyToolName"),
    dropPrompt: document.getElementById("dropPrompt"),
    selectFilesBtn: document.getElementById("selectFilesBtn"),

    stagedMultiListWrap: document.getElementById("stagedMultiListWrap"),
    fileList: document.getElementById("fileList"),
    multiFileSummary: document.getElementById("multiFileSummary"),

    organizerWrap: document.getElementById("organizerWrap"),
    organizerStatus: document.getElementById("organizerStatus"),
    organizerZoomSlider: document.getElementById("organizerZoomSlider"),
    pageGrid: document.getElementById("pageGrid"),

    pdfPreviewWrap: document.getElementById("pdfPreviewWrap"),
    pdfPreviewTitle: document.getElementById("pdfPreviewTitle"),
    pdfPreviewMeta: document.getElementById("pdfPreviewMeta"),
    pdfRasterContainer: document.getElementById("pdfRasterContainer"),
    pdfNativeFrame: document.getElementById("pdfNativeFrame"),
    pdfPreviewZoom: document.getElementById("pdfPreviewZoom"),

    bufferLangTag: document.getElementById("bufferLangTag"),
    bufferFileTitle: document.getElementById("bufferFileTitle"),
    bufferEngineBadge: document.getElementById("bufferEngineBadge"),
    metricO200k: document.getElementById("metricO200k"),
    metricCl100k: document.getElementById("metricCl100k"),
    metricWords: document.getElementById("metricWords"),
    metricLines: document.getElementById("metricLines"),
    bufferCodeWrap: document.getElementById("bufferCodeWrap"),
    bufferGutter: document.getElementById("bufferGutter"),
    bufferEditor: document.getElementById("bufferEditor"),
    bufferMarkdownView: document.getElementById("bufferMarkdownView"),
    bufferWrapBtn: document.getElementById("bufferWrapBtn"),
    copyMdBtn: document.getElementById("copyMdBtn"),
    downloadBufferBtn: document.getElementById("downloadBufferBtn"),

    diffTitle: document.getElementById("diffTitle"),
    diffSummaryBadge: document.getElementById("diffSummaryBadge"),
    diffChangedOnlyWrap: document.getElementById("diffChangedOnlyWrap"),
    diffChangedOnlyChk: document.getElementById("diffChangedOnlyChk"),
    diffExportPdfBtn: document.getElementById("diffExportPdfBtn"),
    diffExportMdBtn: document.getElementById("diffExportMdBtn"),
    diffContainer: document.getElementById("diffContainer"),

    jsonTabTitle: document.getElementById("jsonTabTitle"),
    jsonClientTabs: document.getElementById("jsonClientTabs"),
    jsonGutter: document.getElementById("jsonGutter"),
    jsonViewerCode: document.getElementById("jsonViewerCode"),
    copyJsonBtn: document.getElementById("copyJsonBtn"),
    downloadJsonBtn: document.getElementById("downloadJsonBtn"),

    inspectTabTitle: document.getElementById("inspectTabTitle"),
    inspectFullContainer: document.getElementById("inspectFullContainer"),

    consoleLogList: document.getElementById("consoleLogList"),
    consoleProgressMini: document.getElementById("consoleProgressMini"),
    consoleProgressLabel: document.getElementById("consoleProgressLabel"),
    consoleProgressFill: document.getElementById("consoleProgressFill"),
    consoleProgressPct: document.getElementById("consoleProgressPct"),
    errCountPill: document.getElementById("errCountPill"),

    propToolIdBadge: document.getElementById("propToolIdBadge"),
    toolTitle: document.getElementById("toolTitle"),
    toolSubtitle: document.getElementById("toolSubtitle"),
    propToolTag: document.getElementById("propToolTag"),
    propToolEndpoint: document.getElementById("propToolEndpoint"),
    optionsContainer: document.getElementById("optionsContainer"),
    progressWrap: document.getElementById("progressWrap"),
    progressBar: document.getElementById("progressBar"),
    progressText: document.getElementById("progressText"),
    progressPercent: document.getElementById("progressPercent"),
    errorBox: document.getElementById("errorBox"),
    runBtn: document.getElementById("runBtn"),
    resultCard: document.getElementById("resultCard"),
    resultElapsedPill: document.getElementById("resultElapsedPill"),
    resultStats: document.getElementById("resultStats"),
    downloadLink: document.getElementById("downloadLink"),
    openArtifactTabBtn: document.getElementById("openArtifactTabBtn"),

    statusConnItem: document.getElementById("statusConnItem"),
    statusConnDot: document.getElementById("statusConnDot"),
    statusConnText: document.getElementById("statusConnText"),
    statusGpuItem: document.getElementById("statusGpuItem"),
    statusGpuText: document.getElementById("statusGpuText"),
    statusToolText: document.getElementById("statusToolText"),
    statusPagesText: document.getElementById("statusPagesText"),
    statusTokensText: document.getElementById("statusTokensText"),

    cmdPaletteBackdrop: document.getElementById("cmdPaletteBackdrop"),
    cmdPaletteInput: document.getElementById("cmdPaletteInput"),
    cmdPaletteList: document.getElementById("cmdPaletteList"),
  };

  /* ---------------- CONSOLE LOGGER ---------------- */
  function logLine(tag, message, kind = "info") {
    const d = new Date();
    const ts = d.toTimeString().slice(0, 8) + "." + String(d.getMilliseconds()).padStart(3, "0");
    if (kind === "err") {
      state.errorCount++;
      dom.errCountPill.textContent = String(state.errorCount);
      dom.errCountPill.classList.remove("hidden");
    }
    state.logs.push({ ts, tag, message, kind });
    if (state.logs.length > 400) state.logs.shift();
    renderConsoleLogs();
  }

  function renderConsoleLogs() {
    const filtered = state.logs.filter((l) => {
      if (state.consoleFilter === "err") return l.kind === "err";
      if (state.consoleFilter === "sse") return l.tag === "SSE" || l.tag === "GPU" || l.kind === "gpu";
      return true;
    });
    dom.consoleLogList.innerHTML = filtered
      .map(
        (l) => `
      <div class="log-line">
        <span class="log-time">[${l.ts}]</span>
        <span class="log-tag ${l.kind}">[${escapeHtml(l.tag)}]</span>
        <span class="log-msg">${escapeHtml(l.message)}</span>
      </div>
    `
      )
      .join("");
    dom.consoleLogList.scrollTop = dom.consoleLogList.scrollHeight;
  }

  /* ---------------- THEME ---------------- */
  function applyTheme(theme) {
    state.theme = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", state.theme);
    try {
      localStorage.setItem("localpdf_theme", state.theme);
    } catch (_) {}
    const isLight = state.theme === "light";
    dom.themeIconSun.classList.toggle("hidden", !isLight);
    dom.themeIconMoon.classList.toggle("hidden", isLight);
    dom.themeToggleLabel.textContent = isLight ? "Light" : "Dark";
    dom.statusThemeText.textContent = isLight ? "Light IDE" : "Dark IDE";
  }

  function toggleTheme() {
    applyTheme(state.theme === "dark" ? "light" : "dark");
    logLine("THEME", `Switched to ${state.theme} IDE theme`);
  }

  /* ---------------- PANELS & SIDEBARS ---------------- */
  function switchSidebar(viewName, forceOpen = true) {
    if (forceOpen && state.sidebarCollapsed) {
      setSidebarCollapsed(false);
    } else if (!forceOpen && state.activeSidebar === viewName && !state.sidebarCollapsed) {
      setSidebarCollapsed(true);
      return;
    } else if (state.sidebarCollapsed) {
      setSidebarCollapsed(false);
    }

    state.activeSidebar = viewName;
    const titles = {
      explorer: "EXPLORER",
      inspector: "PDF INSPECTOR",
      mcp: "MCP LINKAGE",
      history: "BATCH & HISTORY",
    };
    dom.leftSidebarTitle.textContent = titles[viewName] || "EXPLORER";

    ["explorer", "inspector", "mcp", "history"].forEach((k) => {
      document.getElementById(`sidebar-${k}`).classList.toggle("hidden", k !== viewName);
    });
    document.querySelectorAll(".activity-btn[data-sidebar]").forEach((b) => {
      b.classList.toggle("active", !state.sidebarCollapsed && b.dataset.sidebar === viewName);
    });
  }

  function setSidebarCollapsed(collapsed) {
    state.sidebarCollapsed = collapsed;
    dom.leftSidebar.classList.toggle("collapsed", collapsed);
    dom.leftResizeHandle.classList.toggle("hidden", collapsed);
    document.getElementById("toggleSidebarBtn").classList.toggle("active", !collapsed);
    document.querySelectorAll(".activity-btn[data-sidebar]").forEach((b) => {
      b.classList.toggle("active", !collapsed && b.dataset.sidebar === state.activeSidebar);
    });
  }

  function setPropsCollapsed(collapsed) {
    state.propsCollapsed = collapsed;
    dom.rightPanel.classList.toggle("collapsed", collapsed);
    dom.rightResizeHandle.classList.toggle("hidden", collapsed);
    document.getElementById("togglePropsBtn").classList.toggle("active", !collapsed);
  }

  function setConsoleCollapsed(collapsed) {
    state.consoleCollapsed = collapsed;
    dom.bottomConsole.classList.toggle("collapsed", collapsed);
    dom.consoleResizeHandle.classList.toggle("hidden", collapsed);
    document.getElementById("toggleConsoleBtn").classList.toggle("active", !collapsed);
  }

  /* ---------------- RESIZE HANDLERS ---------------- */
  function setupResizers() {
    const startDrag = (onMove) => {
      const move = (e) => onMove(e);
      const up = () => {
        document.removeEventListener("mousemove", move);
        document.removeEventListener("mouseup", up);
        document.body.style.userSelect = "";
      };
      document.body.style.userSelect = "none";
      document.addEventListener("mousemove", move);
      document.addEventListener("mouseup", up);
    };

    dom.leftResizeHandle.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const startX = e.clientX;
      const startW = dom.leftSidebar.getBoundingClientRect().width;
      startDrag((ev) => {
        const w = Math.max(180, Math.min(440, startW + (ev.clientX - startX)));
        document.documentElement.style.setProperty("--left-sidebar-w", `${w}px`);
      });
    });

    dom.rightResizeHandle.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const startX = e.clientX;
      const startW = dom.rightPanel.getBoundingClientRect().width;
      startDrag((ev) => {
        const w = Math.max(240, Math.min(460, startW - (ev.clientX - startX)));
        document.documentElement.style.setProperty("--right-panel-w", `${w}px`);
      });
    });

    dom.consoleResizeHandle.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const startY = e.clientY;
      const startH = dom.bottomConsole.getBoundingClientRect().height;
      startDrag((ev) => {
        const h = Math.max(80, Math.min(420, startH - (ev.clientY - startY)));
        document.documentElement.style.setProperty("--bottom-console-h", `${h}px`);
      });
    });
  }

  /* ---------------- EXPLORER TREE & STAGED FILES ---------------- */
  function renderToolTree() {
    const filter = (dom.toolTreeFilter.value || "").trim().toLowerCase();
    dom.toolTreeContainer.innerHTML = "";

    for (const cat of TOOL_CATEGORIES) {
      const catTools = TOOLS.filter((t) => {
        if (t.category !== cat.id) return false;
        if (!filter) return true;
        return (
          t.title.toLowerCase().includes(filter) ||
          t.id.toLowerCase().includes(filter) ||
          t.desc.toLowerCase().includes(filter)
        );
      });
      if (!catTools.length) continue;

      const isCollapsed = !filter && state.collapsedCategories.has(cat.id);
      const sec = document.createElement("div");
      sec.className = `tree-section${isCollapsed ? " collapsed" : ""}`;
      sec.innerHTML = `
        <div class="tree-section-head">
          <svg class="chevron" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="6 9 12 15 18 9" />
          </svg>
          <span>${escapeHtml(cat.label)}</span>
          <span class="tree-count">${catTools.length}</span>
        </div>
        <div class="tree-section-body"></div>
      `;

      sec.querySelector(".tree-section-head").addEventListener("click", () => {
        if (state.collapsedCategories.has(cat.id)) state.collapsedCategories.delete(cat.id);
        else state.collapsedCategories.add(cat.id);
        sec.classList.toggle("collapsed");
      });

      const body = sec.querySelector(".tree-section-body");
      for (const tool of catTools) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `tree-item${state.currentTool && state.currentTool.id === tool.id ? " active" : ""}`;
        btn.dataset.toolId = tool.id;
        const isGpu = tool.tag && (tool.tag.includes("GPU") || tool.tag.includes("CUDA") || tool.tag.includes("OpenCL"));
        btn.innerHTML = `
          <span class="tree-item-code${isGpu ? " gpu" : ""}">${escapeHtml(tool.code)}</span>
          <span class="tree-item-label">${escapeHtml(tool.title)}</span>
          ${isGpu ? '<span class="tree-item-badge">GPU</span>' : ""}
        `;
        btn.addEventListener("click", () => openTool(tool.id));
        body.appendChild(btn);
      }

      dom.toolTreeContainer.appendChild(sec);
    }
  }

  function renderStagedFilesUi() {
    const isCompare = !!(state.currentTool && state.currentTool.isCompare);

    if (isCompare) {
      const a = state.compareFiles.a;
      const b = state.compareFiles.b;
      const count = (a ? 1 : 0) + (b ? 1 : 0);
      dom.stagedFilesCount.textContent = String(count);

      dom.workspaceFileTree.innerHTML = count
        ? `${a ? `<div class="staged-tree-row"><span class="mono-tag">A</span><span class="staged-tree-name">${escapeHtml(a.name)}</span><span class="mono-dim">${formatBytes(a.size)}</span></div>` : ""}
           ${b ? `<div class="staged-tree-row"><span class="mono-tag">B</span><span class="staged-tree-name">${escapeHtml(b.name)}</span><span class="mono-dim">${formatBytes(b.size)}</span></div>` : ""}`
        : '<div class="tree-empty">Select File A and File B to compare.</div>';

      dom.addMoreBtn.classList.add("hidden");
      dom.clearFilesBtn.classList.toggle("hidden", count === 0);

      dom.stagedFilesStrip.innerHTML = `
        <div class="compare-slot-pair">
          <button type="button" class="btn-ide-sm" id="pickCompareABtn">${a ? `A: ${escapeHtml(a.name)} (${formatBytes(a.size)})` : "Select File A"}</button>
          <button type="button" class="btn-ide-sm" id="swapCompareBtn" title="Swap File A and File B">&harr;</button>
          <button type="button" class="btn-ide-sm" id="pickCompareBBtn">${b ? `B: ${escapeHtml(b.name)} (${formatBytes(b.size)})` : "Select File B"}</button>
        </div>
      `;
      document.getElementById("pickCompareABtn").onclick = () => dom.fileInput.click();
      document.getElementById("pickCompareBBtn").onclick = () => dom.fileInputB.click();
      document.getElementById("swapCompareBtn").onclick = () => {
        [state.compareFiles.a, state.compareFiles.b] = [state.compareFiles.b, state.compareFiles.a];
        onFilesChanged();
      };
      updateWorkspaceStatusLabels();
      updateRunButtonState();
      return;
    }

    const files = state.selectedFiles;
    dom.stagedFilesCount.textContent = String(files.length);

    if (!files.length) {
      dom.workspaceFileTree.innerHTML = '<div class="tree-empty">No files staged. Click Open or drop files.</div>';
    } else {
      dom.workspaceFileTree.innerHTML = "";
      files.forEach((f, idx) => {
        const row = document.createElement("div");
        row.className = "staged-tree-row";
        row.innerHTML = `
          <span class="mono-tag">${escapeHtml((f.name.split(".").pop() || "FILE").slice(0, 4))}</span>
          <span class="staged-tree-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>
          <span class="mono-dim">${formatBytes(f.size)}</span>
        `;
        row.querySelector(".staged-tree-name").onclick = () => {
          state.activePreviewFileIdx = idx;
          activateTab("tab-tool");
          renderCenterToolWorkspace();
        };
        dom.workspaceFileTree.appendChild(row);
      });
    }

    dom.addMoreBtn.classList.toggle("hidden", !(state.currentTool && state.currentTool.multiple && files.length > 0));
    dom.clearFilesBtn.classList.toggle("hidden", files.length === 0);

    if (!files.length) {
      dom.stagedFilesStrip.innerHTML = `<span class="staging-hint">Drop local files anywhere in the editor or press Ctrl+O — 0 MB limit</span>`;
    } else {
      dom.stagedFilesStrip.innerHTML = "";
      files.forEach((f, idx) => {
        const chip = document.createElement("div");
        chip.className = `file-chip${idx === state.activePreviewFileIdx ? " active" : ""}`;
        chip.innerHTML = `
          <span class="mono-tag">${escapeHtml((f.name.split(".").pop() || "FILE").slice(0, 4))}</span>
          <span class="file-chip-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>
          <span class="mono-dim">${formatBytes(f.size)}</span>
          <button type="button" class="file-chip-remove" title="Remove file">&times;</button>
        `;
        chip.querySelector(".file-chip-name").onclick = () => {
          state.activePreviewFileIdx = idx;
          activateTab("tab-tool");
          renderStagedFilesUi();
          renderCenterToolWorkspace();
        };
        chip.querySelector(".file-chip-remove").onclick = () => {
          state.selectedFiles.splice(idx, 1);
          if (state.activePreviewFileIdx >= state.selectedFiles.length) {
            state.activePreviewFileIdx = Math.max(0, state.selectedFiles.length - 1);
          }
          onFilesChanged();
        };
        dom.stagedFilesStrip.appendChild(chip);
      });
    }

    updateWorkspaceStatusLabels();
    updateRunButtonState();
  }

  function updateWorkspaceStatusLabels() {
    const tId = state.currentTool ? state.currentTool.id : "none";
    let fileStr = "no file";
    if (state.currentTool && state.currentTool.isCompare) {
      const a = state.compareFiles.a ? state.compareFiles.a.name : "?";
      const b = state.compareFiles.b ? state.compareFiles.b.name : "?";
      fileStr = `${a} vs ${b}`;
    } else if (state.selectedFiles.length) {
      fileStr = state.selectedFiles.length === 1 ? state.selectedFiles[0].name : `${state.selectedFiles.length} files`;
    }
    dom.activeWorkspaceText.textContent = `${tId} (${fileStr})`;
    dom.statusToolText.textContent = `Tool: ${tId}`;
  }

  function updateRunButtonState() {
    const t = state.currentTool;
    if (!t) {
      dom.runBtn.disabled = true;
      return;
    }
    if (t.isCompare) {
      dom.runBtn.disabled = !(state.compareFiles.a && state.compareFiles.b);
    } else if (t.id === "organize") {
      dom.runBtn.disabled = state.selectedFiles.length === 0 || state.organizerPages.length === 0;
    } else if (t.multiple) {
      dom.runBtn.disabled = state.selectedFiles.length < (t.minFiles || 1);
    } else {
      dom.runBtn.disabled = state.selectedFiles.length === 0;
    }
  }

  /* ---------------- EDITOR TABS ---------------- */
  function renderTabsBar() {
    dom.editorTabs.innerHTML = "";
    for (const tab of state.tabs) {
      const el = document.createElement("div");
      el.className = `editor-tab${tab.id === state.activeTabId ? " active" : ""}`;
      el.setAttribute("role", "tab");
      el.innerHTML = `
        <span class="mono-tag">${escapeHtml(tab.tag || "TAB")}</span>
        <span class="editor-tab-title" title="${escapeHtml(tab.title)}">${escapeHtml(tab.title)}</span>
        ${tab.closable ? '<span class="editor-tab-close" title="Close Tab">&times;</span>' : ""}
      `;
      el.addEventListener("click", (e) => {
        if (e.target.classList.contains("editor-tab-close")) closeTab(tab.id);
        else activateTab(tab.id);
      });
      dom.editorTabs.appendChild(el);
    }
  }

  function activateTab(tabId) {
    const tab = state.tabs.find((t) => t.id === tabId);
    if (!tab) return;
    state.activeTabId = tabId;
    renderTabsBar();

    dom.tabPanelTool.classList.toggle("hidden", tab.kind !== "tool");
    dom.tabPanelBuffer.classList.toggle("hidden", tab.kind !== "buffer");
    dom.tabPanelDiff.classList.toggle("hidden", tab.kind !== "diff");
    dom.tabPanelJson.classList.toggle("hidden", tab.kind !== "json");
    dom.tabPanelInspect.classList.toggle("hidden", tab.kind !== "inspect");

    if (tab.kind === "buffer") renderActiveBufferTab();
    else if (tab.kind === "diff") renderActiveDiffTab();
    else if (tab.kind === "json") renderActiveJsonTab();
    else if (tab.kind === "inspect") renderActiveInspectTab();
  }

  function closeTab(tabId) {
    const idx = state.tabs.findIndex((t) => t.id === tabId);
    if (idx === -1 || !state.tabs[idx].closable) return;
    state.tabs.splice(idx, 1);
    state.buffers.delete(tabId);
    state.diffs.delete(tabId);
    state.jsonTabs.delete(tabId);
    if (state.activeTabId === tabId) {
      const next = state.tabs[Math.max(0, idx - 1)] || state.tabs[0];
      activateTab(next.id);
    } else {
      renderTabsBar();
    }
  }

  function openBufferTab(opts) {
    const tabId = opts.id || `buf-${Date.now()}`;
    const existing = state.tabs.find((t) => t.id === tabId);
    const extTag = (opts.filename || "").endsWith(".txt") ? "TXT" : (opts.filename || "").endsWith(".json") ? "JSON" : "MD";
    if (!existing) {
      state.tabs.push({
        id: tabId,
        kind: "buffer",
        title: opts.filename || "buffer.md",
        tag: extTag,
        closable: true,
      });
    } else {
      existing.title = opts.filename || existing.title;
    }

    const stats = computeClientTextStats(opts.text || "");
    state.buffers.set(tabId, {
      filename: opts.filename || "output.md",
      text: opts.text || "",
      engineUsed: opts.engineUsed || "",
      o200k: opts.o200k != null ? opts.o200k : stats.approxTokens,
      cl100k: opts.cl100k != null ? opts.cl100k : stats.approxTokens,
      words: opts.words != null ? opts.words : stats.words,
      chars: opts.chars != null ? opts.chars : stats.chars,
      lines: stats.lines,
      exactServerTokens: opts.o200k != null,
      viewMode: "source",
      wrap: false,
      blobUrl: opts.blobUrl || null,
    });

    activateTab(tabId);
  }

  function renderActiveBufferTab() {
    const buf = state.buffers.get(state.activeTabId);
    if (!buf) return;

    dom.bufferLangTag.textContent = buf.filename.endsWith(".txt") ? "TXT" : buf.filename.endsWith(".json") ? "JSON" : "MD";
    dom.bufferFileTitle.textContent = buf.filename;
    dom.bufferEngineBadge.textContent = buf.engineUsed || "Local Buffer";
    dom.bufferEngineBadge.classList.toggle("hidden", !buf.engineUsed);

    dom.bufferEditor.value = buf.text;
    dom.bufferGutter.textContent = buildLineNumbers(buf.text);
    dom.bufferEditor.setAttribute("wrap", buf.wrap ? "soft" : "off");
    dom.bufferWrapBtn.textContent = `Wrap: ${buf.wrap ? "On" : "Off"}`;

    updateBufferMetricPills(buf);

    document.querySelectorAll("#bufferViewSeg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.bufView === buf.viewMode);
    });
    const isRendered = buf.viewMode === "rendered";
    dom.bufferCodeWrap.classList.toggle("hidden", isRendered);
    dom.bufferMarkdownView.classList.toggle("hidden", !isRendered);
    if (isRendered) {
      dom.bufferMarkdownView.innerHTML = renderSafeMarkdownHtml(buf.text);
    }
  }

  function updateBufferMetricPills(buf) {
    const fmt = (n) => Number(n || 0).toLocaleString();
    const prefix = buf.exactServerTokens ? "" : "~";
    dom.metricO200k.textContent = `o200k: ${prefix}${fmt(buf.o200k)}`;
    dom.metricO200k.classList.add("accent");
    dom.metricCl100k.textContent = `cl100k: ${prefix}${fmt(buf.cl100k)}`;
    dom.metricWords.textContent = `${fmt(buf.words)} words`;
    dom.metricLines.textContent = `${fmt(buf.lines)} lines`;
    dom.statusTokensText.textContent = `o200k: ${prefix}${fmt(buf.o200k)}`;
    dom.statusTokensText.classList.remove("hidden");
  }

  function openDiffTab(leftTitle, rightTitle, leftText, rightText) {
    const tabId = `diff-${Date.now()}`;
    state.tabs.push({
      id: tabId,
      kind: "diff",
      title: `Diff: ${rightTitle}`,
      tag: "DIFF",
      closable: true,
    });
    const ops = computeLineDiff(leftText, rightText);
    state.diffs.set(tabId, {
      isPdfCompare: false,
      leftTitle,
      rightTitle,
      leftText,
      rightText,
      ops,
      mode: "split",
      changedOnly: false,
    });
    activateTab(tabId);
  }

  function openPdfCompareDiffTab(comparePayload, fileA, fileB) {
    const tabId = `diff-pdf-${Date.now()}`;
    state.tabs.push({
      id: tabId,
      kind: "diff",
      title: `Compare: ${comparePayload.file_b || "B"}`,
      tag: "DIF",
      closable: true,
    });
    state.diffs.set(tabId, {
      isPdfCompare: true,
      comparePayload,
      fileA,
      fileB,
      mode: "split",
      changedOnly: false,
    });
    activateTab(tabId);
  }

  function renderActiveDiffTab() {
    const d = state.diffs.get(state.activeTabId);
    if (!d) return;
    dom.diffTitle.textContent = d.isPdfCompare
      ? `${d.comparePayload.file_a || "File A"} <-> ${d.comparePayload.file_b || "File B"}`
      : `${d.leftTitle} <-> ${d.rightTitle}`;
    dom.diffChangedOnlyWrap.classList.toggle("hidden", !d.isPdfCompare);
    dom.diffExportPdfBtn.classList.toggle("hidden", !d.isPdfCompare);
    dom.diffExportMdBtn.classList.toggle("hidden", !d.isPdfCompare);
    dom.diffChangedOnlyChk.checked = !!d.changedOnly;

    document.querySelectorAll("#diffModeSeg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.diffMode === d.mode);
    });
    const rendered = renderDiffHtml(d, d.mode, d.changedOnly);
    dom.diffSummaryBadge.textContent = rendered.summary;
    dom.diffContainer.innerHTML = rendered.html;
  }

  function openJsonTab(title, datasets, defaultKey) {
    const tabId = "tab-json-mcp";
    const existing = state.tabs.find((t) => t.id === tabId);
    if (!existing) {
      state.tabs.push({
        id: tabId,
        kind: "json",
        title: title || "mcp_config.json",
        tag: "JSON",
        closable: true,
      });
    } else {
      existing.title = title || existing.title;
    }
    state.jsonTabs.set(tabId, {
      title: title || "mcp_config.json",
      datasets,
      activeDatasetKey: defaultKey || Object.keys(datasets)[0],
    });
    activateTab(tabId);
  }

  function renderActiveJsonTab() {
    const j = state.jsonTabs.get(state.activeTabId);
    if (!j) return;
    dom.jsonTabTitle.textContent = j.title;

    const keys = Object.keys(j.datasets || {});
    dom.jsonClientTabs.innerHTML = keys
      .map(
        (k) =>
          `<button type="button" class="seg-btn${k === j.activeDatasetKey ? " active" : ""}" data-json-key="${escapeHtml(k)}">${escapeHtml(k)}</button>`
      )
      .join("");
    dom.jsonClientTabs.querySelectorAll(".seg-btn").forEach((b) => {
      b.onclick = () => {
        j.activeDatasetKey = b.dataset.jsonKey;
        renderActiveJsonTab();
      };
    });

    const payload = j.datasets[j.activeDatasetKey];
    const formatted = typeof payload === "string" ? payload : JSON.stringify(payload, null, 2);
    dom.jsonViewerCode.textContent = formatted;
    dom.jsonGutter.textContent = buildLineNumbers(formatted);
  }

  function openInspectTab() {
    const tabId = "tab-inspect";
    const existing = state.tabs.find((t) => t.id === tabId);
    const title = state.inspectFileName ? `Inspect: ${state.inspectFileName}` : "Document Inspector";
    if (!existing) {
      state.tabs.push({ id: tabId, kind: "inspect", title, tag: "META", closable: true });
    } else {
      existing.title = title;
    }
    activateTab(tabId);
  }

  function renderActiveInspectTab() {
    dom.inspectTabTitle.textContent = state.inspectFileName
      ? `Inspector — ${state.inspectFileName}`
      : "Document Structure & Metadata";
    dom.inspectFullContainer.innerHTML = renderInspectorFullTabHtml(state.inspectData, state.inspectFileName);
  }

  /* ---------------- TOOL SELECTION & CENTER WORKSPACE ---------------- */
  function closeProgressStream() {
    if (state.activeEventSource) {
      state.activeEventSource.close();
      state.activeEventSource = null;
    }
  }

  function openTool(toolId) {
    const tool = TOOLS.find((t) => t.id === toolId);
    if (!tool) return;
    state.currentTool = tool;

    const toolTab = state.tabs.find((t) => t.id === "tab-tool");
    if (toolTab) {
      toolTab.title = tool.title;
      toolTab.tag = tool.code;
    }

    closeProgressStream();
    dom.errorBox.classList.add("hidden");
    dom.resultCard.classList.add("hidden");
    dom.progressWrap.classList.add("hidden");

    dom.propToolIdBadge.textContent = tool.id;
    dom.toolTitle.textContent = tool.title;
    dom.toolSubtitle.textContent = tool.desc;
    dom.propToolEndpoint.textContent = `POST ${tool.endpoint}`;
    if (tool.tag) {
      dom.propToolTag.textContent = tool.tag;
      dom.propToolTag.classList.remove("hidden");
    } else {
      dom.propToolTag.classList.add("hidden");
    }
    dom.runBtn.querySelector("span").textContent = tool.btnText;
    renderToolOptions(tool.id, dom.optionsContainer, state.gpuInfo);

    dom.fileInput.accept = tool.accept;
    dom.fileInput.multiple = !!tool.multiple || !!tool.isCompare;
    dom.fileInputB.accept = tool.accept;
    dom.emptyAcceptTag.textContent = tool.accept.split(",")[0].toUpperCase();
    dom.emptyToolName.textContent = tool.title;
    dom.dropPrompt.textContent = tool.isCompare
      ? "Drop 2 PDF files (File A & File B) or click to browse"
      : tool.multiple
      ? "Drop local files here or click to open"
      : "Drop local file here or click to open";

    // Carry over first staged file into Compare A if A is empty
    if (tool.isCompare && !state.compareFiles.a && state.selectedFiles[0]) {
      state.compareFiles.a = state.selectedFiles[0];
    }
    if (!tool.multiple && !tool.isCompare && state.selectedFiles.length > 1) {
      state.selectedFiles = [state.selectedFiles[0]];
      state.activePreviewFileIdx = 0;
    }

    renderToolTree();
    renderTabsBar();
    activateTab("tab-tool");
    renderStagedFilesUi();
    renderCenterToolWorkspace();
  }

  function resetFiles() {
    closeProgressStream();
    state.selectedFiles = [];
    state.compareFiles = { a: null, b: null };
    state.activePreviewFileIdx = 0;
    state.organizerPages.forEach((p) => p.thumbUrl && URL.revokeObjectURL(p.thumbUrl));
    state.organizerPages = [];
    state.inspectData = null;
    state.inspectFileName = null;
    dom.fileInput.value = "";
    dom.fileInputB.value = "";
    dom.errorBox.classList.add("hidden");
    dom.resultCard.classList.add("hidden");
    dom.progressWrap.classList.add("hidden");
    dom.statusPagesText.textContent = "Pages: —";
    dom.inspectorSidebarContent.innerHTML = renderInspectorSidebarHtml(null, null);
    renderStagedFilesUi();
    renderCenterToolWorkspace();
  }

  function handleFiles(incomingList, slot = "auto") {
    const incoming = Array.from(incomingList || []);
    if (!incoming.length || !state.currentTool) return;

    dom.errorBox.classList.add("hidden");
    dom.resultCard.classList.add("hidden");

    if (state.currentTool.isCompare) {
      if (slot === "b") {
        state.compareFiles.b = incoming[0];
      } else if (slot === "a" && incoming.length === 1) {
        state.compareFiles.a = incoming[0];
      } else if (incoming.length >= 2) {
        state.compareFiles.a = incoming[0];
        state.compareFiles.b = incoming[1];
      } else if (!state.compareFiles.a) {
        state.compareFiles.a = incoming[0];
      } else {
        state.compareFiles.b = incoming[0];
      }
      logLine("COMPARE", `Staged A=${state.compareFiles.a ? state.compareFiles.a.name : "-"}, B=${state.compareFiles.b ? state.compareFiles.b.name : "-"}`);
      onFilesChanged();
      return;
    }

    if (state.currentTool.multiple) {
      state.selectedFiles = state.selectedFiles.concat(incoming);
    } else {
      state.selectedFiles = [incoming[0]];
      state.activePreviewFileIdx = 0;
    }

    logLine("FILE", `Staged ${incoming.map((f) => `${f.name} (${formatBytes(f.size)})`).join(", ")}`);
    onFilesChanged();
  }

  function onFilesChanged() {
    renderStagedFilesUi();
    renderCenterToolWorkspace();
    const activeFile = state.currentTool && state.currentTool.isCompare
      ? state.compareFiles.a || state.compareFiles.b
      : state.selectedFiles[state.activePreviewFileIdx];
    if (activeFile && activeFile.name.toLowerCase().endsWith(".pdf")) {
      inspectPdfFile(activeFile, false);
    } else {
      dom.statusPagesText.textContent = "Pages: —";
    }
  }

  function renderCenterToolWorkspace() {
    const tool = state.currentTool;
    dom.emptyWorkspaceState.classList.add("hidden");
    dom.stagedMultiListWrap.classList.add("hidden");
    dom.organizerWrap.classList.add("hidden");
    dom.pdfPreviewWrap.classList.add("hidden");

    if (!tool) return;

    if (tool.isCompare) {
      const a = state.compareFiles.a;
      const b = state.compareFiles.b;
      if (!a && !b) {
        dom.emptyWorkspaceState.classList.remove("hidden");
        return;
      }
      if (a && b) {
        dom.pdfPreviewWrap.classList.remove("hidden");
        dom.pdfPreviewTitle.textContent = `Compare Ready: ${a.name} vs ${b.name}`;
        dom.pdfPreviewMeta.textContent = `${formatBytes(a.size)} vs ${formatBytes(b.size)}`;
        dom.pdfRasterContainer.classList.remove("hidden");
        dom.pdfNativeFrame.classList.add("hidden");
        dom.pdfRasterContainer.innerHTML = `
          <div class="inspect-card" style="width:100%;max-width:640px">
            <div class="inspect-card-head">COMPARE STAGED PAIR</div>
            <div class="inspect-kv-grid">
              <div class="inspect-kv"><div class="inspect-kv-k">Original (A)</div><div class="inspect-kv-v">${escapeHtml(a.name)} (${formatBytes(a.size)})</div></div>
              <div class="inspect-kv"><div class="inspect-kv-k">Modified (B)</div><div class="inspect-kv-v">${escapeHtml(b.name)} (${formatBytes(b.size)})</div></div>
            </div>
            <div style="padding:10px;border-top:1px solid var(--border);display:flex;justify-content:flex-end">
              <button type="button" class="btn-ide-primary" id="inlineRunCompareBtn">Run Compare (Ctrl+Enter)</button>
            </div>
          </div>
        `;
        document.getElementById("inlineRunCompareBtn").onclick = runCurrentTool;
        return;
      }
      renderSingleFilePreview(a || b);
      return;
    }

    const files = state.selectedFiles;
    if (!files.length) {
      dom.emptyWorkspaceState.classList.remove("hidden");
      return;
    }

    if (tool.id === "organize") {
      dom.organizerWrap.classList.remove("hidden");
      loadOrganizerPages(files[0]);
      return;
    }

    if (tool.multiple) {
      dom.stagedMultiListWrap.classList.remove("hidden");
      renderMultiFileTable();
      return;
    }

    renderSingleFilePreview(files[state.activePreviewFileIdx] || files[0]);
  }

  function renderMultiFileTable() {
    const files = state.selectedFiles;
    dom.multiFileSummary.textContent = `${files.length} file${files.length === 1 ? "" : "s"} • ${formatBytes(
      files.reduce((acc, f) => acc + f.size, 0)
    )}`;
    dom.fileList.innerHTML = "";

    files.forEach((file, idx) => {
      const tr = document.createElement("tr");
      const ext = (file.name.split(".").pop() || "FILE").toUpperCase();
      tr.innerHTML = `
        <td class="mono-dim">${idx + 1}</td>
        <td><span title="${escapeHtml(file.name)}">${escapeHtml(file.name)}</span></td>
        <td class="mono-dim">${formatBytes(file.size)}</td>
        <td><span class="mono-tag">${escapeHtml(ext)}</span></td>
        <td>
          <div class="table-actions-cell">
            <button type="button" class="btn-ide-sm" data-act="up" ${idx === 0 ? "disabled" : ""}>Up</button>
            <button type="button" class="btn-ide-sm" data-act="down" ${idx === files.length - 1 ? "disabled" : ""}>Down</button>
            <button type="button" class="btn-ide-sm" data-act="del">&times;</button>
          </div>
        </td>
      `;
      tr.querySelector('[data-act="up"]').onclick = () => {
        [state.selectedFiles[idx - 1], state.selectedFiles[idx]] = [state.selectedFiles[idx], state.selectedFiles[idx - 1]];
        onFilesChanged();
      };
      tr.querySelector('[data-act="down"]').onclick = () => {
        [state.selectedFiles[idx + 1], state.selectedFiles[idx]] = [state.selectedFiles[idx], state.selectedFiles[idx + 1]];
        onFilesChanged();
      };
      tr.querySelector('[data-act="del"]').onclick = () => {
        state.selectedFiles.splice(idx, 1);
        onFilesChanged();
      };
      dom.fileList.appendChild(tr);
    });
  }

  async function renderSingleFilePreview(file) {
    dom.pdfPreviewWrap.classList.remove("hidden");
    dom.pdfPreviewTitle.textContent = file.name;
    dom.pdfPreviewMeta.textContent = formatBytes(file.size);
    const token = ++state.previewRenderToken;

    const lower = file.name.toLowerCase();
    const isPdf = lower.endsWith(".pdf");
    const isImg = /\.(png|jpg|jpeg|webp|bmp|gif|tif|tiff)$/.test(lower);

    if (isImg) {
      dom.pdfRasterContainer.classList.remove("hidden");
      dom.pdfNativeFrame.classList.add("hidden");
      const url = URL.createObjectURL(file);
      dom.pdfRasterContainer.innerHTML = `
        <div class="pdf-page-sheet">
          <div class="pdf-page-sheet-head"><span>IMAGE PREVIEW</span><span>${formatBytes(file.size)}</span></div>
          <img src="${url}" alt="${escapeHtml(file.name)}" style="max-width:${state.pdfPreviewZoom}px" />
        </div>
      `;
      return;
    }

    if (!isPdf) {
      dom.pdfRasterContainer.classList.remove("hidden");
      dom.pdfNativeFrame.classList.add("hidden");
      try {
        const txt = await file.slice(0, 65536).text();
        dom.pdfRasterContainer.innerHTML = `
          <div class="pdf-page-sheet" style="width:100%;max-width:860px;padding:12px">
            <div class="pdf-page-sheet-head"><span>TEXT / DOCUMENT BUFFER PREVIEW (FIRST 64 KB)</span><span>${formatBytes(file.size)}</span></div>
            <pre class="code-pre" style="max-height:520px">${escapeHtml(txt)}</pre>
          </div>
        `;
      } catch (_) {
        dom.pdfRasterContainer.innerHTML = `<div class="sidebar-placeholder">Ready to process ${escapeHtml(file.name)} (${formatBytes(file.size)}).</div>`;
      }
      return;
    }

    if (state.pdfPreviewMode === "iframe") {
      dom.pdfRasterContainer.classList.add("hidden");
      dom.pdfNativeFrame.classList.remove("hidden");
      dom.pdfNativeFrame.src = URL.createObjectURL(file);
      return;
    }

    dom.pdfRasterContainer.classList.remove("hidden");
    dom.pdfNativeFrame.classList.add("hidden");
    dom.pdfRasterContainer.innerHTML = `<div class="mono-dim" style="padding:20px">Inspecting PDF pages...</div>`;

    try {
      const fd = new FormData();
      fd.append("file", file);
      const resp = await fetch("/api/inspect", { method: "POST", body: fd });
      const info = await resp.json();
      if (token !== state.previewRenderToken) return;
      if (!resp.ok) throw new Error(info.detail || "Inspect failed");

      if (info.needs_password) {
        dom.pdfPreviewMeta.textContent = `Encrypted • ${formatBytes(file.size)}`;
        dom.pdfRasterContainer.innerHTML = `<div class="sidebar-placeholder">PDF is password-protected. Run "Unlock PDF" or enter password.</div>`;
        return;
      }

      const total = info.page_count || 0;
      const previewLimit = Math.min(total, 15);
      dom.pdfPreviewMeta.textContent = `${total} page${total === 1 ? "" : "s"} • ${formatBytes(file.size)}`;
      dom.pdfRasterContainer.innerHTML = "";

      for (let p = 1; p <= previewLimit; p++) {
        const sheet = document.createElement("div");
        sheet.className = "pdf-page-sheet";
        sheet.innerHTML = `
          <div class="pdf-page-sheet-head"><span>PAGE ${p} / ${total}</span><span>Rendering...</span></div>
          <div class="mono-dim" style="padding:24px 48px">Loading page ${p}...</div>
        `;
        dom.pdfRasterContainer.appendChild(sheet);
      }
      if (total > previewLimit) {
        const note = document.createElement("div");
        note.className = "mono-dim";
        note.style.padding = "8px";
        note.textContent = `Showing first ${previewLimit} of ${total} pages in raster viewport (switch to Native PDF for full scroll).`;
        dom.pdfRasterContainer.appendChild(note);
      }

      const sheets = dom.pdfRasterContainer.querySelectorAll(".pdf-page-sheet");
      for (let p = 1; p <= previewLimit; p++) {
        if (token !== state.previewRenderToken) return;
        const tfd = new FormData();
        tfd.append("file", file);
        tfd.append("page", String(p));
        tfd.append("max_width", String(state.pdfPreviewZoom));
        const tresp = await fetch("/api/thumbnail", { method: "POST", body: tfd });
        if (token !== state.previewRenderToken) return;
        if (tresp.ok && sheets[p - 1]) {
          const blob = await tresp.blob();
          const imgUrl = URL.createObjectURL(blob);
          const sheet = sheets[p - 1];
          sheet.innerHTML = `
            <div class="pdf-page-sheet-head"><span>PAGE ${p} / ${total}</span><span>${state.pdfPreviewZoom}px</span></div>
            <img src="${imgUrl}" alt="Page ${p}" />
          `;
        }
      }
    } catch (err) {
      if (token !== state.previewRenderToken) return;
      dom.pdfRasterContainer.innerHTML = `<div class="error-box">${escapeHtml(err.message)}</div>`;
    }
  }

  /* ---------------- ORGANIZER GRID ---------------- */
  async function loadOrganizerPages(file) {
    state.organizerPages.forEach((p) => p.thumbUrl && URL.revokeObjectURL(p.thumbUrl));
    state.organizerPages = [];
    dom.pageGrid.innerHTML = "";
    dom.organizerStatus.textContent = "Inspecting PDF...";
    updateRunButtonState();

    const fd = new FormData();
    fd.append("file", file);
    try {
      const resp = await fetch("/api/inspect", { method: "POST", body: fd });
      const info = await resp.json();
      if (!resp.ok) throw new Error(info.detail || "Failed to inspect PDF");
      if (info.needs_password) throw new Error("PDF is password-protected. Unlock it first.");

      const total = info.page_count;
      dom.organizerStatus.textContent = `${total} pages — rendering thumbnails...`;
      state.organizerPages = Array.from({ length: total }, (_, i) => ({ page: i + 1, rotate: 0, thumbUrl: "" }));
      renderPageGrid();
      updateRunButtonState();

      for (let i = 0; i < total; i++) {
        if (!state.currentTool || state.currentTool.id !== "organize") return;
        const tfd = new FormData();
        tfd.append("file", file);
        tfd.append("page", String(i + 1));
        tfd.append("max_width", "240");
        const tresp = await fetch("/api/thumbnail", { method: "POST", body: tfd });
        if (tresp.ok) {
          const blob = await tresp.blob();
          state.organizerPages[i].thumbUrl = URL.createObjectURL(blob);
          const img = dom.pageGrid.querySelector(`img[data-orig="${i + 1}"]`);
          if (img) img.src = state.organizerPages[i].thumbUrl;
        }
      }
      dom.organizerStatus.textContent = `${state.organizerPages.length} pages ready`;
    } catch (err) {
      dom.organizerStatus.textContent = err.message;
      logLine("ERR", err.message, "err");
    }
  }

  function renderPageGrid() {
    dom.pageGrid.innerHTML = "";
    let dragSrcIdx = null;

    state.organizerPages.forEach((item, idx) => {
      const card = document.createElement("div");
      card.className = "page-card";
      card.draggable = true;
      card.innerHTML = `
        <div class="page-thumb-box">
          <img data-orig="${item.page}" src="${item.thumbUrl || ""}" alt="Page ${item.page}" style="transform:rotate(${item.rotate}deg)" />
        </div>
        <div class="page-card-footer">
          <span>Pg ${item.page}${item.rotate ? ` (${item.rotate}°)` : ""}</span>
          <div class="page-card-actions">
            <button type="button" class="btn-ide-sm" data-act="rot" title="Rotate 90 deg">90°</button>
            <button type="button" class="btn-ide-sm" data-act="del" title="Delete page">&times;</button>
          </div>
        </div>
      `;
      card.querySelector('[data-act="rot"]').onclick = () => {
        item.rotate = (item.rotate + 90) % 360;
        renderPageGrid();
      };
      card.querySelector('[data-act="del"]').onclick = () => {
        state.organizerPages.splice(idx, 1);
        renderPageGrid();
        dom.organizerStatus.textContent = `${state.organizerPages.length} pages selected`;
        updateRunButtonState();
      };

      card.addEventListener("dragstart", () => {
        dragSrcIdx = idx;
        card.classList.add("dragging");
      });
      card.addEventListener("dragend", () => card.classList.remove("dragging"));
      card.addEventListener("dragover", (e) => e.preventDefault());
      card.addEventListener("drop", (e) => {
        e.preventDefault();
        if (dragSrcIdx === null || dragSrcIdx === idx) return;
        const [moved] = state.organizerPages.splice(dragSrcIdx, 1);
        state.organizerPages.splice(idx, 0, moved);
        renderPageGrid();
      });
      dom.pageGrid.appendChild(card);
    });
  }

  /* ---------------- DEEP INSPECT & BOOKMARKS ---------------- */
  async function inspectPdfFile(file, openTabAfter = false, password = "") {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    if (password) fd.append("password", password);

    let info = null;
    try {
      let resp = await fetch("/api/inspect-deep", { method: "POST", body: fd });
      if (resp.status === 404) {
        const fbFd = new FormData();
        fbFd.append("file", file);
        resp = await fetch("/api/inspect", { method: "POST", body: fbFd });
      }
      info = await resp.json();
      if (!resp.ok) throw new Error(info.detail || "Inspection failed");
    } catch (err) {
      logLine("INSPECT", err.message, "err");
      if (openTabAfter) {
        dom.errorBox.textContent = err.message;
        dom.errorBox.classList.remove("hidden");
      }
      return;
    }

    state.inspectData = info;
    state.inspectFileName = file.name;
    dom.statusPagesText.textContent = info.needs_password ? "Pages: Locked" : `Pages: ${info.page_count}`;
    dom.inspectorSidebarContent.innerHTML = renderInspectorSidebarHtml(info, file.name);
    const sanBtn = document.getElementById("sideInspectSanitizeBtn");
    if (sanBtn) {
      sanBtn.onclick = () => {
        state.selectedFiles = [file];
        openTool("sanitize");
      };
    }

    if (openTabAfter) {
      logLine("INSPECT", `Inspected ${file.name} (${info.page_count ?? "?"} pages)`, "ok");
      openInspectTab();
    } else if (state.activeTabId === "tab-inspect") {
      renderActiveInspectTab();
    }
  }

  async function exportBookmarksAction(fmt) {
    const file = state.selectedFiles[state.activePreviewFileIdx] || state.selectedFiles[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("fmt", fmt);
    try {
      const resp = await fetch("/api/bookmarks", { method: "POST", body: fd });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      if (fmt === "json") {
        const data = await resp.json();
        openBufferTab({
          filename: `${file.name.replace(/\.pdf$/i, "")}_bookmarks.json`,
          text: JSON.stringify(data, null, 2),
          engineUsed: "PyMuPDF Outline",
        });
      } else {
        const txt = await resp.text();
        openBufferTab({
          filename: `${file.name.replace(/\.pdf$/i, "")}_bookmarks.md`,
          text: txt,
          engineUsed: "PyMuPDF Outline",
        });
      }
    } catch (err) {
      logLine("BOOKMARKS", err.message, "err");
    }
  }

  /* ---------------- MCP LINKAGE ---------------- */
  async function loadMcpInfo() {
    try {
      const resp = await fetch("/api/mcp/info");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.mcpInfo = data;
      state.mcpOnline = true;
      dom.mcpHeaderPill.classList.add("online");
      dom.mcpHeaderPill.classList.remove("offline");
      dom.mcpHeaderText.textContent = `MCP: ${Array.isArray(data.tools) ? data.tools.length : "OK"}`;
      logLine("MCP", `Connected to MCP endpoint (${Array.isArray(data.tools) ? data.tools.length : 0} tools)`, "ok");
    } catch (_) {
      state.mcpInfo = null;
      state.mcpOnline = false;
      dom.mcpHeaderPill.classList.remove("online");
      dom.mcpHeaderPill.classList.add("offline");
      dom.mcpHeaderText.textContent = "MCP: Template";
    }
    renderMcpSidebar();
  }

  function getMcpClientConfigs() {
    if (state.mcpInfo && state.mcpInfo.configs && typeof state.mcpInfo.configs === "object") {
      return state.mcpInfo.configs;
    }
    if (state.mcpInfo && state.mcpInfo.clients && typeof state.mcpInfo.clients === "object") {
      return state.mcpInfo.clients;
    }
    return buildFallbackMcpConfigs();
  }

  function renderMcpSidebar() {
    dom.mcpSidebarContent.innerHTML = renderMcpSidebarHtml(state.mcpInfo, state.mcpOnline);
    const configs = getMcpClientConfigs();

    dom.mcpSidebarContent.querySelectorAll("[data-mcp-copy]").forEach((btn) => {
      btn.onclick = async () => {
        const key = btn.dataset.mcpCopy;
        const payload = configs[key] || Object.values(configs)[0];
        try {
          await navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
          const prev = btn.textContent;
          btn.textContent = "Copied";
          logLine("MCP", `Copied ${key} MCP client JSON to clipboard`, "ok");
          setTimeout(() => (btn.textContent = prev), 1200);
        } catch (_) {}
      };
    });

    dom.mcpSidebarContent.querySelectorAll("[data-mcp-tool-idx]").forEach((btn) => {
      btn.onclick = () => {
        const idx = Number(btn.dataset.mcpToolIdx);
        const t = state.mcpInfo && state.mcpInfo.tools && state.mcpInfo.tools[idx];
        if (!t) return;
        const name = typeof t === "string" ? t : t.name || "tool";
        openJsonTab(`mcp_tool_${name}.json`, { Schema: t, "Client Configs": configs }, "Schema");
      };
    });
  }

  /* ---------------- RUN TOOL & SSE STREAM ---------------- */
  function makeJobId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return `${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
  }

  function setProgressUi(pct, text, indeterminate = false) {
    dom.progressBar.classList.toggle("indeterminate", indeterminate);
    if (!indeterminate) {
      dom.progressBar.style.width = `${Math.max(0, Math.min(100, pct))}%`;
    }
    dom.progressPercent.textContent = indeterminate ? "..." : `${Math.round(pct)}%`;
    dom.progressText.textContent = text;

    dom.consoleProgressMini.classList.remove("hidden");
    dom.consoleProgressLabel.textContent = text;
    dom.consoleProgressFill.style.width = `${indeterminate ? 100 : Math.max(0, Math.min(100, pct))}%`;
    dom.consoleProgressPct.textContent = indeterminate ? "..." : `${Math.round(pct)}%`;
  }

  async function runCompareExport(modeOverride) {
    const d = state.diffs.get(state.activeTabId);
    if (!d || !d.fileA || !d.fileB) return;
    const fd = new FormData();
    fd.append("file_a", d.fileA);
    fd.append("file_b", d.fileB);
    fd.append("mode", modeOverride);
    fd.append("dpi", "120");
    fd.append("include_visual", "true");
    fd.append("use_gpu", state.gpuInfo.opencl_available ? "true" : "false");

    logLine("COMPARE", `Exporting comparison report as .${modeOverride}...`);
    try {
      const resp = await fetch("/api/compare", { method: "POST", body: fd });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const blob = await resp.blob();
      if (modeOverride === "md") {
        const text = await blob.text();
        openBufferTab({ filename: "compare_diff.md", text, engineUsed: "LocalPDF Compare" });
      } else {
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "compare_diff.pdf";
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
      logLine("COMPARE", `Exported compare_diff.${modeOverride}`, "ok");
    } catch (err) {
      logLine("ERR", err.message, "err");
    }
  }

  function extractDownloadFilename(disposition, contentType) {
    const disp = disposition || "";
    const starMatch = /filename\*\s*=\s*[^']*''([^;\r\n]+)/i.exec(disp);
    if (starMatch && starMatch[1]) {
      const raw = starMatch[1].trim().replace(/^"(.*)"$/, "$1");
      try {
        return decodeURIComponent(raw);
      } catch (_) {
        return raw;
      }
    }
    const plainMatch = /filename\s*=\s*"?([^";\r\n]+)"?/i.exec(disp);
    if (plainMatch && plainMatch[1]) {
      return plainMatch[1].trim();
    }
    const ct = (contentType || "").toLowerCase();
    if (ct.includes("text/markdown")) return "output.md";
    if (ct.includes("text/plain")) return "output.txt";
    if (ct.includes("application/zip")) return "output.zip";
    if (ct.includes("application/json")) return "output.json";
    if (ct.includes("image/png")) return "output.png";
    if (ct.includes("image/jpeg")) return "output.jpg";
    return "output.pdf";
  }

  async function runCurrentTool() {
    const tool = state.currentTool;
    if (!tool || dom.runBtn.disabled) return;
    if (!tool.isCompare && !state.selectedFiles.length) return;
    if (tool.isCompare && !(state.compareFiles.a && state.compareFiles.b)) return;

    if (tool.isJsonAction) {
      const pwEl = document.getElementById("optInspectPass");
      logLine("RUN", `Deep inspecting ${state.selectedFiles[0].name} via ${tool.endpoint}`);
      await inspectPdfFile(state.selectedFiles[0], true, pwEl ? pwEl.value : "");
      return;
    }

    closeProgressStream();
    dom.errorBox.classList.add("hidden");
    dom.resultCard.classList.add("hidden");
    dom.progressWrap.classList.remove("hidden");
    setProgressUi(0, "Streaming to local engine...", false);
    dom.runBtn.disabled = true;

    const inputNames = tool.isCompare
      ? `${state.compareFiles.a.name} vs ${state.compareFiles.b.name}`
      : state.selectedFiles.map((f) => f.name).join(", ");
    logLine("RUN", `Executing ${tool.id} (${tool.endpoint}) on ${inputNames}`);

    const hasBackendProgress = !!tool.hasProgress;
    const jobId = hasBackendProgress ? makeJobId() : null;
    const fd = buildFormData(tool, state.selectedFiles, state.organizerPages, state.compareFiles);
    if (jobId) fd.append("job_id", jobId);

    let uploadFinished = false;
    let sseStarted = false;
    let lastSseMsg = "";

    const startSse = () => {
      if (!jobId || sseStarted) return;
      sseStarted = true;
      setProgressUi(0, "Starting on local GPU/CPU...", true);
      state.activeEventSource = new EventSource(`/api/progress-stream/${encodeURIComponent(jobId)}`);
      state.activeEventSource.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          if (data.phase === "waiting") {
            setProgressUi(0, data.message || "Waiting for engine...", true);
            return;
          }
          const pct = Number(data.percent || 0);
          const msg = data.message || "Processing...";
          const isInit = pct === 0 && !data.done;
          setProgressUi(pct, msg, isInit);
          if (msg !== lastSseMsg) {
            lastSseMsg = msg;
            logLine("SSE", `${msg} (${Math.round(pct)}%)`, "gpu");
          }
          if (data.done) closeProgressStream();
        } catch (_) {}
      };
      state.activeEventSource.onerror = () => closeProgressStream();
    };

    const xhr = new XMLHttpRequest();
    xhr.open("POST", tool.endpoint, true);
    xhr.responseType = "blob";

    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && !uploadFinished) {
        const pct = Math.round((e.loaded / e.total) * 100);
        if (pct < 100) {
          setProgressUi(pct, `Staging local stream (${pct}%)...`, false);
        } else {
          uploadFinished = true;
          if (hasBackendProgress) startSse();
          else setProgressUi(100, `Running ${tool.title}...`, true);
        }
      }
    };

    xhr.onload = async () => {
      closeProgressStream();
      dom.progressWrap.classList.add("hidden");
      dom.progressBar.classList.remove("indeterminate");
      dom.consoleProgressMini.classList.add("hidden");
      updateRunButtonState();

      if (xhr.status >= 200 && xhr.status < 300) {
        const blob = xhr.response;
        const ctype = (xhr.getResponseHeader("Content-Type") || "").toLowerCase();

        // Handle JSON Compare / Bookmarks responses cleanly
        if (ctype.includes("application/json")) {
          const jsonText = await blob.text();
          const parsed = JSON.parse(jsonText);

          if (tool.id === "compare") {
            const sum = parsed.summary || {};
            dom.resultStats.innerHTML = `
              <div class="result-stats-row"><span class="k">Similarity</span><span class="v">${sum.similarity != null ? `${(sum.similarity * 100).toFixed(1)}%` : "—"}</span></div>
              <div class="result-stats-row"><span class="k">Changed Pages</span><span class="v">${sum.changed_pages ?? 0}</span></div>
              <div class="result-stats-row"><span class="k">Diff Lines</span><span class="v">+${sum.added_lines ?? 0} / -${sum.removed_lines ?? 0}</span></div>
              ${sum.gpu_provider ? `<div class="result-stats-row"><span class="k">Accelerator</span><span class="v">${escapeHtml(sum.gpu_provider)}</span></div>` : ""}
            `;
            dom.resultElapsedPill.textContent = sum.elapsed_ms ? `${sum.elapsed_ms} ms` : "";
            const jsonBlobUrl = URL.createObjectURL(new Blob([JSON.stringify(parsed, null, 2)], { type: "application/json" }));
            dom.downloadLink.href = jsonBlobUrl;
            dom.downloadLink.download = "compare_result.json";
            dom.resultCard.classList.remove("hidden");
            openPdfCompareDiffTab(parsed, state.compareFiles.a, state.compareFiles.b);
            logLine("COMPARE", `Compared ${parsed.file_a} vs ${parsed.file_b} (${sum.changed_pages ?? 0} changed pages)`, "ok");
            return;
          }

          if (tool.id === "bookmarks") {
            const fname = `${state.selectedFiles[0].name.replace(/\.pdf$/i, "")}_bookmarks.json`;
            const formatted = JSON.stringify(parsed, null, 2);
            const url = URL.createObjectURL(new Blob([formatted], { type: "application/json" }));
            dom.downloadLink.href = url;
            dom.downloadLink.download = fname;
            dom.resultStats.innerHTML = `<div class="result-stats-row"><span class="k">Bookmarks</span><span class="v">${parsed.count ?? (parsed.bookmarks || []).length}</span></div>`;
            dom.resultCard.classList.remove("hidden");
            openBufferTab({ filename: fname, text: formatted, engineUsed: "PyMuPDF Outline", blobUrl: url });
            logLine("BOOKMARKS", `Extracted ${parsed.count ?? 0} outline entries`, "ok");
            return;
          }
        }

        if (state.lastResultBlobUrl) URL.revokeObjectURL(state.lastResultBlobUrl);
        state.lastResultBlobUrl = URL.createObjectURL(blob);

        const disp = xhr.getResponseHeader("Content-Disposition") || "";
        const filename = extractDownloadFilename(disp, ctype);

        const origSize = Number(xhr.getResponseHeader("X-Original-Size") || 0);
        const outSize = Number(xhr.getResponseHeader("X-Output-Size") || blob.size);
        const pages = xhr.getResponseHeader("X-Page-Count");
        const gpuProv = xhr.getResponseHeader("X-Gpu-Provider");
        const engineUsed = xhr.getResponseHeader("X-Engine-Used");
        const ocrPages = xhr.getResponseHeader("X-Ocr-Pages");
        const elapsedMs = xhr.getResponseHeader("X-Elapsed-Ms");
        const tokenCount = xhr.getResponseHeader("X-Token-Count");
        const tokenCl100k = xhr.getResponseHeader("X-Token-Count-Cl100k");
        const wordCount = xhr.getResponseHeader("X-Word-Count");
        const charCount = xhr.getResponseHeader("X-Char-Count");
        const redactedCount = xhr.getResponseHeader("X-Redacted-Count");
        const pagesRedacted = xhr.getResponseHeader("X-Pages-Redacted");
        const sanitizedItems = xhr.getResponseHeader("X-Sanitized-Items");
        const flatWidgets = xhr.getResponseHeader("X-Flattened-Widgets");
        const flatAnnots = xhr.getResponseHeader("X-Flattened-Annots");
        const croppedPages = xhr.getResponseHeader("X-Cropped-Pages");
        const transformedPages = xhr.getResponseHeader("X-Transformed-Pages");
        const cmpSimilarity = xhr.getResponseHeader("X-Similarity");
        const cmpChangedPages = xhr.getResponseHeader("X-Changed-Pages");
        const cmpAdded = xhr.getResponseHeader("X-Added-Lines");
        const cmpRemoved = xhr.getResponseHeader("X-Removed-Lines");
        const batchTotal = xhr.getResponseHeader("X-Batch-Total");
        const batchOk = xhr.getResponseHeader("X-Batch-Succeeded");
        const batchErr = xhr.getResponseHeader("X-Batch-Failed");

        let savingsText = "";
        if (tool.id === "compress" && origSize > 0 && outSize < origSize) {
          const pct = (((origSize - outSize) / origSize) * 100).toFixed(1);
          savingsText = `-${pct}%`;
        }

        const fmtNum = (v) => Number(v).toLocaleString();
        const rows = [
          ["File", escapeHtml(filename)],
          ["Size", `${formatBytes(origSize)} -> ${formatBytes(outSize)}`],
        ];
        if (savingsText) rows.push(["Saved", `<span style="color:var(--success);font-weight:700">${savingsText}</span>`]);
        if (pages && Number(pages) > 0) rows.push(["Pages", pages]);
        if (redactedCount !== null) {
          rows.push(["Redacted", `<span style="color:var(--warning);font-weight:700">${redactedCount} matches${pagesRedacted !== null ? ` (${pagesRedacted}p)` : ""}</span>`]);
        }
        if (sanitizedItems !== null) rows.push(["Sanitized", escapeHtml(sanitizedItems)]);
        if (flatWidgets !== null || flatAnnots !== null) rows.push(["Flattened", `${flatWidgets || 0} fields / ${flatAnnots || 0} annots`]);
        if (croppedPages !== null) rows.push(["Cropped Pages", croppedPages]);
        if (transformedPages !== null) rows.push(["Transformed Pages", transformedPages]);
        if (cmpSimilarity !== null) {
          rows.push(["Compare", `${(Number(cmpSimilarity) * 100).toFixed(1)}% sim (${cmpChangedPages || 0}p, +${cmpAdded || 0}/-${cmpRemoved || 0})`]);
        }
        if (batchTotal !== null) rows.push(["Batch", `${batchOk || 0}/${batchTotal} ok (${batchErr || 0} err)`]);
        if (tokenCount !== null) {
          rows.push(["o200k", `<span style="color:var(--gpu);font-weight:700">${fmtNum(tokenCount)}</span>`]);
          if (tokenCl100k !== null) rows.push(["cl100k", fmtNum(tokenCl100k)]);
          rows.push(["Words / Chars", `${fmtNum(wordCount || 0)} / ${fmtNum(charCount || 0)}`]);
        }
        if (engineUsed) rows.push(["Engine", escapeHtml(engineUsed)]);
        if (ocrPages && Number(ocrPages) > 0) rows.push(["OCR Pages", ocrPages]);
        if (gpuProv) rows.push(["Accelerator", escapeHtml(gpuProv)]);

        dom.resultStats.innerHTML = rows
          .map(([k, v]) => `<div class="result-stats-row"><span class="k">${k}</span><span class="v">${v}</span></div>`)
          .join("");
        dom.resultElapsedPill.textContent = elapsedMs && Number(elapsedMs) > 0 ? `${elapsedMs} ms` : "";

        dom.downloadLink.href = state.lastResultBlobUrl;
        dom.downloadLink.download = filename;
        dom.resultCard.classList.remove("hidden");

        const isTextBuffer =
          filename.endsWith(".md") ||
          filename.endsWith(".txt") ||
          filename.endsWith(".json") ||
          tool.id === "markitdown" ||
          tool.id === "extract-text";
        let textPayload = null;
        if (isTextBuffer) {
          textPayload = await blob.text();
          openBufferTab({
            id: `buf-${filename}-${Date.now()}`,
            filename,
            text: textPayload,
            engineUsed,
            o200k: tokenCount !== null ? Number(tokenCount) : null,
            cl100k: tokenCl100k !== null ? Number(tokenCl100k) : null,
            words: wordCount !== null ? Number(wordCount) : null,
            chars: charCount !== null ? Number(charCount) : null,
            blobUrl: state.lastResultBlobUrl,
          });
        }

        state.lastResultMeta = { filename, blob, blobUrl: state.lastResultBlobUrl, isTextBuffer, textPayload };
        if (pages && Number(pages) > 0) dom.statusPagesText.textContent = `Pages: ${pages}`;

        state.history.unshift({
          ts: new Date().toTimeString().slice(0, 8),
          toolId: tool.id,
          toolTitle: tool.title,
          filename,
          origSize,
          outSize,
          savingsText,
          elapsedMs,
          blobUrl: state.lastResultBlobUrl,
          isTextBuffer,
          textPayload,
          engineUsed,
          tokenCount,
          tokenCl100k,
          wordCount,
          charCount,
        });
        renderHistorySidebar();

        const summaryParts = [
          `${filename}`,
          `${formatBytes(origSize)} -> ${formatBytes(outSize)}${savingsText ? ` (${savingsText})` : ""}`,
        ];
        if (redactedCount !== null) summaryParts.push(`redacted=${redactedCount}`);
        if (batchTotal !== null) summaryParts.push(`batch=${batchOk}/${batchTotal}`);
        if (gpuProv) summaryParts.push(`hw=${gpuProv}`);
        if (elapsedMs && Number(elapsedMs) > 0) summaryParts.push(`${elapsedMs}ms`);
        logLine(tool.id.toUpperCase(), summaryParts.join(" | "), "ok");
      } else {
        let msg = `Processing failed (HTTP ${xhr.status})`;
        try {
          const text = await xhr.response.text();
          const parsed = JSON.parse(text);
          if (parsed.detail) msg = parsed.detail;
        } catch (_) {}
        dom.errorBox.textContent = msg;
        dom.errorBox.classList.remove("hidden");
        logLine("ERR", `${tool.id}: ${msg}`, "err");
      }
    };

    xhr.onerror = () => {
      closeProgressStream();
      dom.progressWrap.classList.add("hidden");
      dom.progressBar.classList.remove("indeterminate");
      dom.consoleProgressMini.classList.add("hidden");
      updateRunButtonState();
      const msg = "Could not connect to local LocalPDF server.";
      dom.errorBox.textContent = msg;
      dom.errorBox.classList.remove("hidden");
      logLine("ERR", msg, "err");
    };

    xhr.send(fd);
  }

  function renderHistorySidebar() {
    dom.historyCountLabel.textContent = `${state.history.length} run${state.history.length === 1 ? "" : "s"}`;
    if (!state.history.length) {
      dom.historySidebarContent.innerHTML = '<div class="sidebar-placeholder">Executed jobs, byte savings, and artifacts appear here.</div>';
      return;
    }

    dom.historySidebarContent.innerHTML = "";
    state.history.forEach((h, idx) => {
      const card = document.createElement("div");
      card.className = "history-item";
      card.innerHTML = `
        <div class="history-item-head">
          <span>${escapeHtml(h.toolTitle)}</span>
          <span class="mono-dim">${h.ts}</span>
        </div>
        <div class="history-item-meta">${escapeHtml(h.filename)}</div>
        <div class="history-item-meta">${formatBytes(h.origSize)} -> ${formatBytes(h.outSize)}${h.savingsText ? ` (${h.savingsText})` : ""}${h.elapsedMs ? ` • ${h.elapsedMs}ms` : ""}</div>
        <div class="history-item-actions">
          <a class="btn-ide-sm" href="${h.blobUrl}" download="${escapeHtml(h.filename)}" style="text-decoration:none">Download</a>
          ${h.isTextBuffer ? `<button type="button" class="btn-ide-sm" data-open-buf="${idx}">Open Buffer</button>` : ""}
        </div>
      `;
      const bufBtn = card.querySelector("[data-open-buf]");
      if (bufBtn) {
        bufBtn.onclick = () => {
          openBufferTab({
            filename: h.filename,
            text: h.textPayload || "",
            engineUsed: h.engineUsed,
            o200k: h.tokenCount != null ? Number(h.tokenCount) : null,
            cl100k: h.tokenCl100k != null ? Number(h.tokenCl100k) : null,
            words: h.wordCount != null ? Number(h.wordCount) : null,
            chars: h.charCount != null ? Number(h.charCount) : null,
            blobUrl: h.blobUrl,
          });
        };
      }
      dom.historySidebarContent.appendChild(card);
    });
  }

  /* ---------------- COMMAND PALETTE (Ctrl+K) ---------------- */
  function getPaletteCommands() {
    const items = TOOLS.map((t) => ({
      id: `tool:${t.id}`,
      tag: t.code,
      title: t.title,
      sub: `${t.category} • ${t.endpoint}`,
      kbd: "",
      run: () => openTool(t.id),
    }));

    items.push(
      {
        id: "cmd:open-file",
        tag: "FILE",
        title: "Open Local File(s)",
        sub: "Stage PDF, images, or Office documents into active tool",
        kbd: "Ctrl+O",
        run: () => dom.fileInput.click(),
      },
      {
        id: "cmd:run-tool",
        tag: "RUN",
        title: "Run Active Tool",
        sub: `Execute ${state.currentTool ? state.currentTool.title : "current tool"}`,
        kbd: "Ctrl+Enter",
        run: () => runCurrentTool(),
      },
      {
        id: "cmd:toggle-theme",
        tag: "VIEW",
        title: "Toggle Dark / Light IDE Theme",
        sub: `Current: ${state.theme}`,
        kbd: "",
        run: () => toggleTheme(),
      },
      {
        id: "cmd:toggle-sidebar",
        tag: "VIEW",
        title: "Toggle Left Sidebar",
        sub: "Show or collapse Explorer / Inspector / MCP sidebar",
        kbd: "Ctrl+B",
        run: () => setSidebarCollapsed(!state.sidebarCollapsed),
      },
      {
        id: "cmd:toggle-console",
        tag: "VIEW",
        title: "Toggle Bottom Output Console",
        sub: "Show or collapse terminal logs & SSE progress",
        kbd: "Ctrl+`",
        run: () => setConsoleCollapsed(!state.consoleCollapsed),
      },
      {
        id: "cmd:toggle-props",
        tag: "VIEW",
        title: "Toggle Right Properties Panel",
        sub: "Show or collapse parameters & artifact inspector",
        kbd: "",
        run: () => setPropsCollapsed(!state.propsCollapsed),
      },
      {
        id: "cmd:view-mcp",
        tag: "MCP",
        title: "Open MCP Linkage & Client Configs",
        sub: "Inspect MCP server status, tool catalog & JSON snippets",
        kbd: "",
        run: () => {
          switchSidebar("mcp", true);
          openJsonTab("mcp_config.json", getMcpClientConfigs(), "antigravity");
        },
      },
      {
        id: "cmd:view-inspector",
        tag: "META",
        title: "Open PDF Document Inspector",
        sub: "Inspect page dimensions, metadata, security flags, and outline",
        kbd: "",
        run: () => {
          switchSidebar("inspector", true);
          if (state.selectedFiles[0]) inspectPdfFile(state.selectedFiles[0], true);
          else openInspectTab();
        },
      },
      {
        id: "cmd:clear-console",
        tag: "LOG",
        title: "Clear Output Console",
        sub: "Reset console log buffer",
        kbd: "",
        run: () => {
          state.logs = [];
          state.errorCount = 0;
          dom.errCountPill.classList.add("hidden");
          renderConsoleLogs();
        },
      }
    );
    return items;
  }

  function openCommandPalette() {
    state.cmdPaletteOpen = true;
    state.cmdSelectedIdx = 0;
    dom.cmdPaletteBackdrop.classList.remove("hidden");
    dom.cmdPaletteInput.value = "";
    filterCommandPalette();
    setTimeout(() => dom.cmdPaletteInput.focus(), 10);
  }

  function closeCommandPalette() {
    state.cmdPaletteOpen = false;
    dom.cmdPaletteBackdrop.classList.add("hidden");
  }

  function filterCommandPalette() {
    const q = (dom.cmdPaletteInput.value || "").trim().toLowerCase();
    const all = getPaletteCommands();
    if (!q) {
      state.cmdFiltered = all;
    } else {
      const scored = [];
      for (const c of all) {
        const titleL = c.title.toLowerCase();
        const idL = c.id.toLowerCase();
        const subL = c.sub.toLowerCase();
        const tagL = c.tag.toLowerCase();
        let score = 0;
        if (titleL.startsWith(q) || idL === `tool:${q}`) score = 100;
        else if (titleL.includes(q)) score = 70;
        else if (idL.includes(q) || tagL.includes(q)) score = 50;
        else if (subL.includes(q)) score = 20;
        if (score > 0) scored.push({ c, score });
      }
      scored.sort((a, b) => b.score - a.score);
      state.cmdFiltered = scored.map((x) => x.c);
    }
    if (state.cmdSelectedIdx >= state.cmdFiltered.length) state.cmdSelectedIdx = 0;
    renderCommandPaletteList();
  }

  function renderCommandPaletteList() {
    if (!state.cmdFiltered.length) {
      dom.cmdPaletteList.innerHTML = '<div class="sidebar-placeholder" style="margin:6px">No matching tools or commands.</div>';
      return;
    }
    dom.cmdPaletteList.innerHTML = "";
    state.cmdFiltered.forEach((cmd, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `cmd-item${idx === state.cmdSelectedIdx ? " selected" : ""}`;
      btn.innerHTML = `
        <div class="cmd-item-main">
          <span class="mono-tag">${escapeHtml(cmd.tag)}</span>
          <span class="cmd-item-title">${escapeHtml(cmd.title)}</span>
          <span class="cmd-item-sub">${escapeHtml(cmd.sub)}</span>
        </div>
        ${cmd.kbd ? `<kbd>${escapeHtml(cmd.kbd)}</kbd>` : ""}
      `;
      btn.onclick = () => {
        closeCommandPalette();
        cmd.run();
      };
      dom.cmdPaletteList.appendChild(btn);
    });
  }

  /* ---------------- SYSTEM INFO & HEALTH ---------------- */
  async function loadSystemInfo() {
    try {
      const resp = await fetch("/api/system-info");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.gpuInfo = await resp.json();
      const modes = [];
      if (state.gpuInfo.cuda_available) modes.push("CUDA");
      if (state.gpuInfo.opencl_available) modes.push("OpenCL");
      if (modes.length > 0) {
        dom.gpuPill.classList.add("active");
        dom.gpuPillText.textContent = `${modes.join("+")} • ${state.gpuInfo.gpu_name}`;
        dom.statusGpuText.textContent = `GPU: ${modes.join("+")}`;
        logLine("GPU", `Detected ${state.gpuInfo.gpu_name} (${modes.join(" + ")})`, "gpu");
      } else {
        dom.gpuPill.classList.remove("active");
        dom.gpuPillText.textContent = "CPU Mode";
        dom.statusGpuText.textContent = "GPU: CPU";
        logLine("SYS", "No GPU providers detected; using CPU mode");
      }
      if (state.currentTool) {
        renderToolOptions(state.currentTool.id, dom.optionsContainer, state.gpuInfo);
      }
    } catch (_) {
      dom.gpuPillText.textContent = "CPU Mode";
      dom.statusGpuText.textContent = "GPU: Offline";
    }
  }

  async function checkServerHealth() {
    try {
      const resp = await fetch("/api/health");
      const ok = resp.ok;
      dom.statusConnDot.className = `status-dot ${ok ? "connected" : "err"}`;
      dom.statusConnText.textContent = ok ? "Local: Connected" : "Local: Error";
    } catch (_) {
      dom.statusConnDot.className = "status-dot err";
      dom.statusConnText.textContent = "Local: Disconnected";
    }
  }

  /* ---------------- EVENT WIRING ---------------- */
  function bindEvents() {
    dom.themeToggleBtn.onclick = toggleTheme;
    dom.statusThemeBtn.onclick = toggleTheme;
    document.getElementById("brandBtn").onclick = () => switchSidebar("explorer", true);
    document.getElementById("toggleSidebarBtn").onclick = () => setSidebarCollapsed(!state.sidebarCollapsed);
    document.getElementById("collapseSidebarBtn").onclick = () => setSidebarCollapsed(true);
    document.getElementById("togglePropsBtn").onclick = () => setPropsCollapsed(!state.propsCollapsed);
    document.getElementById("collapsePropsBtn").onclick = () => setPropsCollapsed(true);
    document.getElementById("toggleConsoleBtn").onclick = () => setConsoleCollapsed(!state.consoleCollapsed);
    document.getElementById("collapseConsoleBtn").onclick = () => setConsoleCollapsed(true);

    dom.mcpHeaderPill.onclick = () => switchSidebar("mcp", true);
    dom.gpuPill.onclick = () => loadSystemInfo();
    dom.statusGpuItem.onclick = () => loadSystemInfo();
    dom.statusConnItem.onclick = () => checkServerHealth();

    document.querySelectorAll(".activity-btn[data-sidebar]").forEach((btn) => {
      btn.onclick = () => switchSidebar(btn.dataset.sidebar, false);
    });
    document.getElementById("activityOpenFileBtn").onclick = () => dom.fileInput.click();
    document.getElementById("activityCmdBtn").onclick = openCommandPalette;

    dom.toolTreeFilter.addEventListener("input", renderToolTree);

    // Inspector sidebar & tab buttons
    document.getElementById("inspectRunBtn").onclick = () => {
      if (state.selectedFiles[0]) inspectPdfFile(state.selectedFiles[0], false);
      else dom.fileInput.click();
    };
    document.getElementById("inspectOpenTabBtn").onclick = () => {
      if (state.selectedFiles[0]) inspectPdfFile(state.selectedFiles[0], true);
      else openInspectTab();
    };
    document.getElementById("openInspectorFromBarBtn").onclick = () => {
      if (state.selectedFiles[0]) inspectPdfFile(state.selectedFiles[0], true);
      else openInspectTab();
    };
    document.getElementById("inspectRefreshTabBtn").onclick = () => {
      if (state.selectedFiles[0]) inspectPdfFile(state.selectedFiles[0], true);
    };
    document.getElementById("inspectExportBmJsonBtn").onclick = () => exportBookmarksAction("json");
    document.getElementById("inspectExportBmMdBtn").onclick = () => exportBookmarksAction("md");
    document.getElementById("inspectSanitizeBtn").onclick = () => {
      if (state.selectedFiles[0]) openTool("sanitize");
    };
    document.getElementById("copyInspectJsonBtn").onclick = async () => {
      if (!state.inspectData) return;
      try {
        await navigator.clipboard.writeText(JSON.stringify(state.inspectData, null, 2));
      } catch (_) {}
    };

    // MCP buttons
    document.getElementById("mcpRefreshBtn").onclick = loadMcpInfo;
    document.getElementById("mcpOpenConfigTabBtn").onclick = () => {
      const datasets = Object.assign({}, getMcpClientConfigs());
      if (state.mcpInfo) datasets.server_info = state.mcpInfo;
      openJsonTab("mcp_config.json", datasets, Object.keys(datasets)[0]);
    };

    // History & Batch
    document.getElementById("openBatchToolBtn").onclick = () => openTool("batch");
    document.getElementById("clearHistoryBtn").onclick = () => {
      state.history = [];
      renderHistorySidebar();
    };

    // File open & drag-drop
    dom.openFileBtn.onclick = () => dom.fileInput.click();
    dom.addMoreBtn.onclick = () => dom.fileInput.click();
    dom.clearFilesBtn.onclick = resetFiles;
    dom.selectFilesBtn.onclick = (e) => {
      e.stopPropagation();
      dom.fileInput.click();
    };
    dom.dropzone.onclick = () => dom.fileInput.click();
    dom.fileInput.onchange = () => {
      handleFiles(dom.fileInput.files, state.currentTool && state.currentTool.isCompare ? "a" : "auto");
      dom.fileInput.value = "";
    };
    dom.fileInputB.onchange = () => {
      handleFiles(dom.fileInputB.files, "b");
      dom.fileInputB.value = "";
    };

    dom.editorCanvas.addEventListener("dragover", (e) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) {
        e.preventDefault();
        dom.editorCanvas.classList.add("is-dragover");
      }
    });
    dom.editorCanvas.addEventListener("dragleave", (e) => {
      if (!dom.editorCanvas.contains(e.relatedTarget)) {
        dom.editorCanvas.classList.remove("is-dragover");
      }
    });
    dom.editorCanvas.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        e.preventDefault();
        dom.editorCanvas.classList.remove("is-dragover");
        handleFiles(e.dataTransfer.files, "auto");
      }
    });

    // Organizer controls
    dom.organizerZoomSlider.addEventListener("input", () => {
      dom.pageGrid.style.setProperty("--org-card-w", `${dom.organizerZoomSlider.value}px`);
    });
    document.getElementById("organizerRotateAllBtn").onclick = () => {
      state.organizerPages.forEach((p) => (p.rotate = (p.rotate + 90) % 360));
      renderPageGrid();
    };
    document.getElementById("organizerResetBtn").onclick = () => {
      if (state.selectedFiles[0]) loadOrganizerPages(state.selectedFiles[0]);
    };

    // PDF preview controls
    document.querySelectorAll("#pdfPreviewModeSeg .seg-btn").forEach((b) => {
      b.onclick = () => {
        state.pdfPreviewMode = b.dataset.previewMode;
        document.querySelectorAll("#pdfPreviewModeSeg .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
        if (state.selectedFiles[state.activePreviewFileIdx]) {
          renderSingleFilePreview(state.selectedFiles[state.activePreviewFileIdx]);
        }
      };
    });
    dom.pdfPreviewZoom.onchange = () => {
      state.pdfPreviewZoom = Number(dom.pdfPreviewZoom.value) || 760;
      if (state.selectedFiles[state.activePreviewFileIdx]) {
        renderSingleFilePreview(state.selectedFiles[state.activePreviewFileIdx]);
      }
    };
    document.getElementById("pdfPreviewInspectBtn").onclick = () => {
      if (state.selectedFiles[state.activePreviewFileIdx]) {
        inspectPdfFile(state.selectedFiles[state.activePreviewFileIdx], true);
      }
    };

    // Buffer Editor events
    dom.bufferEditor.addEventListener("scroll", () => {
      dom.bufferGutter.scrollTop = dom.bufferEditor.scrollTop;
    });
    dom.bufferEditor.addEventListener("input", () => {
      const buf = state.buffers.get(state.activeTabId);
      if (!buf) return;
      buf.text = dom.bufferEditor.value;
      buf.exactServerTokens = false;
      const stats = computeClientTextStats(buf.text);
      buf.o200k = stats.approxTokens;
      buf.cl100k = stats.approxTokens;
      buf.words = stats.words;
      buf.chars = stats.chars;
      buf.lines = stats.lines;
      dom.bufferGutter.textContent = buildLineNumbers(buf.text);
      updateBufferMetricPills(buf);
    });
    document.querySelectorAll("#bufferViewSeg .seg-btn").forEach((b) => {
      b.onclick = () => {
        const buf = state.buffers.get(state.activeTabId);
        if (!buf) return;
        buf.viewMode = b.dataset.bufView;
        renderActiveBufferTab();
      };
    });
    dom.bufferWrapBtn.onclick = () => {
      const buf = state.buffers.get(state.activeTabId);
      if (!buf) return;
      buf.wrap = !buf.wrap;
      renderActiveBufferTab();
    };
    dom.copyMdBtn.onclick = async () => {
      const buf = state.buffers.get(state.activeTabId);
      if (!buf) return;
      try {
        await navigator.clipboard.writeText(buf.text);
        dom.copyMdBtn.textContent = "Copied";
        setTimeout(() => (dom.copyMdBtn.textContent = "Copy"), 1200);
      } catch (_) {}
    };
    dom.downloadBufferBtn.onclick = () => {
      const buf = state.buffers.get(state.activeTabId);
      if (!buf) return;
      const blob = new Blob([buf.text], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = buf.filename || "buffer.md";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };

    // Compare buffers & Diff controls
    document.getElementById("compareBuffersBtn").onclick = () => {
      const bufs = Array.from(state.buffers.values());
      if (bufs.length >= 2) {
        const a = bufs[bufs.length - 2];
        const b = bufs[bufs.length - 1];
        openDiffTab(a.filename, b.filename, a.text, b.text);
      } else {
        openTool("compare");
      }
    };
    dom.diffChangedOnlyChk.onchange = () => {
      const d = state.diffs.get(state.activeTabId);
      if (!d) return;
      d.changedOnly = dom.diffChangedOnlyChk.checked;
      renderActiveDiffTab();
    };
    dom.diffExportPdfBtn.onclick = () => runCompareExport("pdf");
    dom.diffExportMdBtn.onclick = () => runCompareExport("md");
    document.querySelectorAll("#diffModeSeg .seg-btn").forEach((b) => {
      b.onclick = () => {
        const d = state.diffs.get(state.activeTabId);
        if (!d) return;
        d.mode = b.dataset.diffMode;
        renderActiveDiffTab();
      };
    });

    // JSON viewer copy/save
    dom.copyJsonBtn.onclick = async () => {
      try {
        await navigator.clipboard.writeText(dom.jsonViewerCode.textContent);
        dom.copyJsonBtn.textContent = "Copied";
        setTimeout(() => (dom.copyJsonBtn.textContent = "Copy JSON"), 1200);
      } catch (_) {}
    };
    dom.downloadJsonBtn.onclick = () => {
      const j = state.jsonTabs.get(state.activeTabId);
      const blob = new Blob([dom.jsonViewerCode.textContent], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = (j && j.title) || "mcp_config.json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };

    // Console tabs & clear
    document.querySelectorAll(".console-tab").forEach((b) => {
      b.onclick = () => {
        state.consoleFilter = b.dataset.console;
        document.querySelectorAll(".console-tab").forEach((x) => x.classList.toggle("active", x === b));
        renderConsoleLogs();
      };
    });
    document.getElementById("clearConsoleBtn").onclick = () => {
      state.logs = [];
      state.errorCount = 0;
      dom.errCountPill.classList.add("hidden");
      renderConsoleLogs();
    };

    // Properties run / reset / preview
    dom.runBtn.onclick = runCurrentTool;
    document.getElementById("resetOptsBtn").onclick = () => {
      if (state.currentTool) {
        renderToolOptions(state.currentTool.id, dom.optionsContainer, state.gpuInfo);
        logLine("OPTS", `Reset options for ${state.currentTool.id}`);
      }
    };
    dom.openArtifactTabBtn.onclick = () => {
      const art = state.lastResultMeta;
      if (!art) return;
      if (art.isTextBuffer) {
        openBufferTab({ filename: art.filename, text: art.textPayload || "" });
      } else if (art.filename.toLowerCase().endsWith(".pdf")) {
        const outFile = new File([art.blob], art.filename, { type: "application/pdf" });
        state.selectedFiles = [outFile];
        state.activePreviewFileIdx = 0;
        activateTab("tab-tool");
        onFilesChanged();
      }
    };

    // Command Palette
    document.getElementById("cmdPaletteTrigger").onclick = openCommandPalette;
    document.getElementById("statusCmdHint").onclick = openCommandPalette;
    dom.cmdPaletteBackdrop.addEventListener("click", (e) => {
      if (e.target === dom.cmdPaletteBackdrop) closeCommandPalette();
    });
    dom.cmdPaletteInput.addEventListener("input", () => {
      state.cmdSelectedIdx = 0;
      filterCommandPalette();
    });
    dom.cmdPaletteInput.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (state.cmdFiltered.length) {
          state.cmdSelectedIdx = (state.cmdSelectedIdx + 1) % state.cmdFiltered.length;
          renderCommandPaletteList();
        }
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (state.cmdFiltered.length) {
          state.cmdSelectedIdx = (state.cmdSelectedIdx - 1 + state.cmdFiltered.length) % state.cmdFiltered.length;
          renderCommandPaletteList();
        }
      } else if (e.key === "Enter") {
        e.preventDefault();
        const chosen = state.cmdFiltered[state.cmdSelectedIdx];
        if (chosen) {
          closeCommandPalette();
          chosen.run();
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        closeCommandPalette();
      }
    });

    // Global Keyboard Shortcuts
    document.addEventListener("keydown", (e) => {
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (state.cmdPaletteOpen) closeCommandPalette();
        else openCommandPalette();
      } else if (e.key === "Escape" && state.cmdPaletteOpen) {
        e.preventDefault();
        closeCommandPalette();
      } else if (mod && e.key === "Enter") {
        if (!state.cmdPaletteOpen && !dom.runBtn.disabled) {
          e.preventDefault();
          runCurrentTool();
        }
      } else if (mod && e.key.toLowerCase() === "o") {
        e.preventDefault();
        dom.fileInput.click();
      } else if (mod && e.key.toLowerCase() === "b") {
        e.preventDefault();
        setSidebarCollapsed(!state.sidebarCollapsed);
      } else if (mod && e.key === "`") {
        e.preventDefault();
        setConsoleCollapsed(!state.consoleCollapsed);
      }
    });
  }

  /* ---------------- BOOT ---------------- */
  function init() {
    applyTheme(state.theme);
    setupResizers();
    bindEvents();
    openTool("compress");
    renderHistorySidebar();
    logLine("SYS", "LocalPDF Studio IDE initialized (local stream mode, 0 MB cap)");
    checkServerHealth();
    loadSystemInfo();
    loadMcpInfo();
  }

  init();
})(window);
