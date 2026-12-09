/* IDE Center Workspace View Renderers: Code Buffer, Safe Markdown, Line Diff, PDF Compare, Deep Inspector, MCP */
(function (global) {
  "use strict";

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
    return `${(bytes / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 2)} ${units[i]}`;
  }

  function buildLineNumbers(text) {
    const count = text ? text.split("\n").length : 1;
    const lines = new Array(count);
    for (let i = 0; i < count; i++) {
      lines[i] = String(i + 1);
    }
    return lines.join("\n");
  }

  function computeClientTextStats(text) {
    const str = text || "";
    const words = str.trim() ? str.trim().split(/\s+/).length : 0;
    const chars = str.length;
    const lines = str ? str.split("\n").length : 1;
    const approxTokens = chars ? Math.max(1, Math.ceil(chars / 4)) : 0;
    return { words, chars, lines, approxTokens };
  }

  function renderSafeMarkdownHtml(mdText) {
    const escaped = escapeHtml(mdText || "");
    const blocks = [];
    let idx = 0;

    const withFences = escaped.replace(/```([\w-]*)\n([\s\S]*?)```/g, function (_, lang, code) {
      const token = `__CODE_BLOCK_${idx++}__`;
      blocks.push(`<pre><code class="lang-${lang}">${code}</code></pre>`);
      return token;
    });

    const lines = withFences.split("\n");
    const out = [];
    let inList = false;

    const closeList = () => {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
    };

    const inlineFormat = (s) => {
      return s
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>");
    };

    for (const raw of lines) {
      const trimmed = raw.trim();
      if (/^__CODE_BLOCK_\d+__$/.test(trimmed)) {
        closeList();
        const bi = Number(trimmed.replace(/\D/g, ""));
        out.push(blocks[bi] || "");
        continue;
      }
      if (!trimmed) {
        closeList();
        continue;
      }
      if (/^---+$/.test(trimmed)) {
        closeList();
        out.push("<hr />");
        continue;
      }
      const hm = /^(#{1,4})\s+(.+)$/.exec(trimmed);
      if (hm) {
        closeList();
        const lvl = hm[1].length;
        out.push(`<h${lvl}>${inlineFormat(hm[2])}</h${lvl}>`);
        continue;
      }
      if (trimmed.startsWith("&gt; ")) {
        closeList();
        out.push(`<blockquote>${inlineFormat(trimmed.slice(5))}</blockquote>`);
        continue;
      }
      if (/^[-*]\s+/.test(trimmed)) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${inlineFormat(trimmed.replace(/^[-*]\s+/, ""))}</li>`);
        continue;
      }
      closeList();
      out.push(`<p>${inlineFormat(trimmed)}</p>`);
    }
    closeList();
    return out.join("\n") || '<p class="mono-dim">(Empty buffer)</p>';
  }

  /* LCS Line Diff for Text Buffers */
  function computeLineDiff(leftText, rightText) {
    const a = (leftText || "").split("\n");
    const b = (rightText || "").split("\n");
    const maxLines = 1500;
    const aSlice = a.slice(0, maxLines);
    const bSlice = b.slice(0, maxLines);
    const m = aSlice.length;
    const n = bSlice.length;

    if (m * n > 250000) {
      const ops = [];
      const len = Math.max(m, n);
      for (let i = 0; i < len; i++) {
        const la = i < m ? aSlice[i] : null;
        const lb = i < n ? bSlice[i] : null;
        if (la === lb) {
          ops.push({ type: "eq", left: la, right: lb, lnA: i + 1, lnB: i + 1 });
        } else {
          if (la !== null) ops.push({ type: "del", left: la, right: null, lnA: i + 1, lnB: null });
          if (lb !== null) ops.push({ type: "add", left: null, right: lb, lnA: null, lnB: i + 1 });
        }
      }
      return ops;
    }

    const dp = Array.from({ length: m + 1 }, () => new Int32Array(n + 1));
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        if (aSlice[i] === bSlice[j]) {
          dp[i][j] = dp[i + 1][j + 1] + 1;
        } else {
          dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
        }
      }
    }

    const ops = [];
    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (aSlice[i] === bSlice[j]) {
        ops.push({ type: "eq", left: aSlice[i], right: bSlice[j], lnA: i + 1, lnB: j + 1 });
        i++;
        j++;
      } else if (dp[i + 1][j] >= dp[i][j + 1]) {
        ops.push({ type: "del", left: aSlice[i], right: null, lnA: i + 1, lnB: null });
        i++;
      } else {
        ops.push({ type: "add", left: null, right: bSlice[j], lnA: null, lnB: j + 1 });
        j++;
      }
    }
    while (i < m) {
      ops.push({ type: "del", left: aSlice[i], right: null, lnA: i + 1, lnB: null });
      i++;
    }
    while (j < n) {
      ops.push({ type: "add", left: null, right: bSlice[j], lnA: null, lnB: j + 1 });
      j++;
    }
    return ops;
  }

  function renderUnifiedPatchLines(unifiedText, mode) {
    const rawLines = (unifiedText || "").split("\n");
    if (mode === "unified") {
      return rawLines
        .map((ln, idx) => {
          const isAdd = ln.startsWith("+") && !ln.startsWith("+++");
          const isDel = ln.startsWith("-") && !ln.startsWith("---");
          const cls = isAdd ? "add" : isDel ? "del" : "";
          const sign = isAdd ? "+" : isDel ? "-" : " ";
          const body = isAdd || isDel ? ln.slice(1) : ln;
          return `<div class="diff-line ${cls}"><span class="diff-ln">${idx + 1}</span><span class="diff-sign">${sign}</span><span>${escapeHtml(body)}</span></div>`;
        })
        .join("");
    }
    // Side-by-side split from unified diff lines
    const leftRows = [];
    const rightRows = [];
    let lnA = 1;
    let lnB = 1;
    for (const ln of rawLines) {
      if (ln.startsWith("---") || ln.startsWith("+++") || ln.startsWith("@@")) {
        leftRows.push(`<div class="diff-line"><span class="diff-ln"></span><span class="diff-sign"> </span><span class="mono-dim">${escapeHtml(ln)}</span></div>`);
        rightRows.push(`<div class="diff-line"><span class="diff-ln"></span><span class="diff-sign"> </span><span class="mono-dim">${escapeHtml(ln)}</span></div>`);
      } else if (ln.startsWith("-")) {
        leftRows.push(`<div class="diff-line del"><span class="diff-ln">${lnA++}</span><span class="diff-sign">-</span><span>${escapeHtml(ln.slice(1))}</span></div>`);
        rightRows.push(`<div class="diff-line"><span class="diff-ln"></span><span class="diff-sign"> </span><span></span></div>`);
      } else if (ln.startsWith("+")) {
        leftRows.push(`<div class="diff-line"><span class="diff-ln"></span><span class="diff-sign"> </span><span></span></div>`);
        rightRows.push(`<div class="diff-line add"><span class="diff-ln">${lnB++}</span><span class="diff-sign">+</span><span>${escapeHtml(ln.slice(1))}</span></div>`);
      } else {
        const body = ln.startsWith(" ") ? ln.slice(1) : ln;
        leftRows.push(`<div class="diff-line"><span class="diff-ln">${lnA++}</span><span class="diff-sign"> </span><span>${escapeHtml(body)}</span></div>`);
        rightRows.push(`<div class="diff-line"><span class="diff-ln">${lnB++}</span><span class="diff-sign"> </span><span>${escapeHtml(body)}</span></div>`);
      }
    }
    return `
      <div class="diff-split-grid">
        <div class="diff-pane">${leftRows.join("")}</div>
        <div class="diff-pane">${rightRows.join("")}</div>
      </div>
    `;
  }

  function renderPdfCompareDiffHtml(cmp, mode, changedOnly) {
    const s = cmp.summary || {};
    const pages = Array.isArray(cmp.pages) ? cmp.pages : [];
    const filtered = changedOnly ? pages.filter((p) => p.changed) : pages;

    const simPct = s.similarity != null ? `${(Number(s.similarity) * 100).toFixed(1)}%` : "—";
    const summaryStr = `${s.changed_pages ?? 0}/${Math.max(s.pages_a || 0, s.pages_b || 0)} changed • ${simPct} similar`;

    const summaryBar = `
      <div class="diff-summary-strip">
        <span class="metric-chip">A: ${escapeHtml(cmp.file_a || "File A")} (${s.pages_a ?? "?"}p)</span>
        <span class="metric-chip">B: ${escapeHtml(cmp.file_b || "File B")} (${s.pages_b ?? "?"}p)</span>
        <span class="metric-chip accent">Similarity: ${simPct}</span>
        <span class="metric-chip">+${s.added_lines ?? 0} / -${s.removed_lines ?? 0} lines</span>
        ${s.gpu_provider ? `<span class="metric-chip">${escapeHtml(s.gpu_provider)}</span>` : ""}
        ${s.elapsed_ms ? `<span class="metric-chip">${s.elapsed_ms} ms</span>` : ""}
      </div>
    `;

    if (!filtered.length) {
      return {
        summary: summaryStr,
        html: `${summaryBar}<div class="sidebar-placeholder" style="margin:14px">No page differences found for current filter.</div>`,
      };
    }

    const pageBlocks = filtered
      .map((pg) => {
        const pSim = pg.similarity != null ? `${(Number(pg.similarity) * 100).toFixed(1)}%` : "—";
        const pxRatio = pg.visual_diff_ratio != null ? `${(Number(pg.visual_diff_ratio) * 100).toFixed(2)}%` : null;
        const hasVisual = !!(pg.page_a_b64 || pg.page_b_b64 || pg.visual_diff_b64);
        const visualHtml = hasVisual
          ? `
            <div class="diff-visual-grid">
              ${pg.page_a_b64 ? `<div class="diff-visual-box"><span>ORIGINAL (A) — P.${pg.page}</span><img src="data:image/png;base64,${pg.page_a_b64}" alt="Page ${pg.page} A" /></div>` : ""}
              ${pg.page_b_b64 ? `<div class="diff-visual-box"><span>MODIFIED (B) — P.${pg.page}</span><img src="data:image/png;base64,${pg.page_b_b64}" alt="Page ${pg.page} B" /></div>` : ""}
              ${pg.visual_diff_b64 ? `<div class="diff-visual-box"><span>PIXEL DIFF OVERLAY</span><img src="data:image/png;base64,${pg.visual_diff_b64}" alt="Diff Page ${pg.page}" /></div>` : ""}
            </div>
          `
          : "";

        const diffText = pg.diff_unified
          ? renderUnifiedPatchLines(pg.diff_unified, mode)
          : `<div class="mono-dim" style="padding:8px 10px">No text line changes on page ${pg.page}.</div>`;

        return `
          <div class="diff-page-card">
            <div class="diff-page-head">
              <span>Page ${pg.page}</span>
              <div>
                <span class="flag-pill ${pg.changed ? "warn" : "ok"}">${pg.changed ? "CHANGED" : "IDENTICAL"}</span>
                <span class="mono-badge">sim ${pSim}</span>
                ${pxRatio ? `<span class="mono-badge">px diff ${pxRatio}</span>` : ""}
                <span class="mono-badge">+${pg.added ?? 0} / -${pg.removed ?? 0}</span>
              </div>
            </div>
            ${visualHtml}
            <div>${diffText}</div>
          </div>
        `;
      })
      .join("");

    return {
      summary: summaryStr,
      html: `${summaryBar}${pageBlocks}`,
    };
  }

  function renderDiffHtml(diffData, mode, changedOnly) {
    if (!diffData) {
      return { summary: "0 changes", html: '<div class="sidebar-placeholder" style="margin:16px">No comparison data loaded.</div>' };
    }
    if (diffData.isPdfCompare && diffData.comparePayload) {
      return renderPdfCompareDiffHtml(diffData.comparePayload, mode, changedOnly);
    }

    const leftTitle = escapeHtml(diffData.leftTitle || "Original (A)");
    const rightTitle = escapeHtml(diffData.rightTitle || "Modified (B)");
    const ops = diffData.ops || computeLineDiff(diffData.leftText || "", diffData.rightText || "");

    let added = 0;
    let removed = 0;
    for (const op of ops) {
      if (op.type === "add") added++;
      else if (op.type === "del") removed++;
    }

    if (mode === "unified") {
      const rows = ops
        .map((op) => {
          const cls = op.type === "add" ? "add" : op.type === "del" ? "del" : "";
          const sign = op.type === "add" ? "+" : op.type === "del" ? "-" : " ";
          const ln = op.lnB != null ? op.lnB : op.lnA != null ? op.lnA : "";
          const txt = op.type === "del" ? op.left : op.right != null ? op.right : op.left;
          return `<div class="diff-line ${cls}"><span class="diff-ln">${ln}</span><span class="diff-sign">${sign}</span><span>${escapeHtml(txt || "")}</span></div>`;
        })
        .join("");
      return {
        summary: `+${added} / -${removed} lines`,
        html: `<div class="diff-pane-head">${leftTitle} -> ${rightTitle}</div><div>${rows}</div>`,
      };
    }

    const leftRows = [];
    const rightRows = [];
    for (const op of ops) {
      if (op.type === "eq") {
        leftRows.push(`<div class="diff-line"><span class="diff-ln">${op.lnA}</span><span class="diff-sign"> </span><span>${escapeHtml(op.left)}</span></div>`);
        rightRows.push(`<div class="diff-line"><span class="diff-ln">${op.lnB}</span><span class="diff-sign"> </span><span>${escapeHtml(op.right)}</span></div>`);
      } else if (op.type === "del") {
        leftRows.push(`<div class="diff-line del"><span class="diff-ln">${op.lnA}</span><span class="diff-sign">-</span><span>${escapeHtml(op.left)}</span></div>`);
        rightRows.push(`<div class="diff-line"><span class="diff-ln"></span><span class="diff-sign"> </span><span></span></div>`);
      } else if (op.type === "add") {
        leftRows.push(`<div class="diff-line"><span class="diff-ln"></span><span class="diff-sign"> </span><span></span></div>`);
        rightRows.push(`<div class="diff-line add"><span class="diff-ln">${op.lnB}</span><span class="diff-sign">+</span><span>${escapeHtml(op.right)}</span></div>`);
      }
    }

    return {
      summary: `+${added} / -${removed} lines`,
      html: `
        <div class="diff-split-grid">
          <div class="diff-pane">
            <div class="diff-pane-head">${leftTitle}</div>
            ${leftRows.join("")}
          </div>
          <div class="diff-pane">
            <div class="diff-pane-head">${rightTitle}</div>
            ${rightRows.join("")}
          </div>
        </div>
      `,
    };
  }

  function renderInspectorSidebarHtml(info, filename) {
    if (!info) {
      return '<div class="sidebar-placeholder">Stage a PDF and click "Inspect Staged" to read structural metadata, risk flags, and outline.</div>';
    }
    const meta = info.metadata || {};
    const rows = [
      ["File", filename || "document.pdf"],
      ["Pages", info.page_count != null ? String(info.page_count) : "—"],
      ["Size", formatBytes(info.file_size || 0)],
      ["Locked", info.needs_password ? "Yes" : "No"],
      ["Encrypted", info.is_encrypted ? "Yes" : "No"],
    ];
    if (info.has_xmp != null) rows.push(["XMP", info.has_xmp ? "Present" : "None"]);
    if (info.is_form_pdf != null) rows.push(["AcroForm", info.is_form_pdf ? `Yes (${info.widget_count ?? 0} widgets)` : "No"]);
    if (info.has_javascript != null) rows.push(["JavaScript", info.has_javascript ? "YES (Risk)" : "None"]);
    if (info.annot_count != null) rows.push(["Annots / Links", `${info.annot_count} / ${info.link_count ?? 0}`]);
    if (Array.isArray(info.embedded_files)) rows.push(["Attachments", String(info.embedded_files.length)]);
    if (meta.title) rows.push(["Title", meta.title]);
    if (meta.author) rows.push(["Author", meta.author]);
    if (meta.creator) rows.push(["Creator", meta.creator]);
    if (meta.producer) rows.push(["Producer", meta.producer]);

    let html = `
      <div class="side-card">
        <div class="side-card-title"><span>DOCUMENT SUMMARY</span><span class="mono-tag">PDF</span></div>
        ${rows.map(([k, v]) => `<div class="side-kv"><span class="k">${escapeHtml(k)}</span><span class="v" title="${escapeHtml(v)}">${escapeHtml(v)}</span></div>`).join("")}
        <div style="margin-top:8px;display:flex;gap:4px">
          <button type="button" class="btn-ide-sm" id="sideInspectSanitizeBtn" style="flex:1">Sanitize PDF</button>
        </div>
      </div>
    `;

    const bookmarks = info.bookmarks || info.outline || [];
    if (Array.isArray(bookmarks) && bookmarks.length) {
      html += `
        <div class="side-card">
          <div class="side-card-title"><span>BOOKMARKS / OUTLINE</span><span class="mono-badge">${bookmarks.length}</span></div>
          ${bookmarks
            .slice(0, 40)
            .map(
              (b) =>
                `<div class="side-kv"><span class="k" style="padding-left:${Math.min(3, (b.level || 1) - 1) * 8}px">${escapeHtml(b.title || "Untitled")}</span><span class="v">p.${b.page || "?"}</span></div>`
            )
            .join("")}
        </div>
      `;
    }

    const pageSizes = info.page_sizes || info.pages || [];
    if (Array.isArray(pageSizes) && pageSizes.length) {
      html += `
        <div class="side-card">
          <div class="side-card-title"><span>PAGE GEOMETRY</span><span class="mono-badge">${pageSizes.length}</span></div>
          ${pageSizes
            .slice(0, 30)
            .map((p) => {
              const w = Math.round(p.width_pt ?? p.width ?? 0);
              const h = Math.round(p.height_pt ?? p.height ?? 0);
              return `<div class="side-kv"><span class="k">Page ${p.page}</span><span class="v">${w}x${h} pt (${p.rotation ?? 0}°)</span></div>`;
            })
            .join("")}
        </div>
      `;
    }

    return html;
  }

  function renderInspectorFullTabHtml(info, filename) {
    if (!info) {
      return '<div class="sidebar-placeholder">No inspection payload available. Stage a PDF and run Inspect.</div>';
    }
    const meta = info.metadata || {};
    const perms = info.permissions || {};
    const summaryPairs = [
      ["Filename", filename || "document.pdf"],
      ["Page Count", String(info.page_count ?? "—")],
      ["File Size", `${formatBytes(info.file_size || 0)} (${info.file_size || 0} B)`],
      ["Encrypted / Locked", `${info.is_encrypted ? "Encrypted" : "Plain"} / ${info.needs_password ? "Locked" : "Unlocked"}`],
      ["Permissions", info.permissions ? `print:${perms.print} copy:${perms.copy} mod:${perms.modify} annot:${perms.annotate}` : "—"],
      ["XMP Metadata", info.has_xmp ? "Present" : "None"],
      ["AcroForm / JS", `Form:${info.is_form_pdf ? `Yes (${info.widget_count ?? 0})` : "No"} • JS:${info.has_javascript ? "YES" : "No"}`],
      ["Annots / Links", `${info.annot_count ?? 0} annotations / ${info.link_count ?? 0} links`],
      ["Title", meta.title || "—"],
      ["Author", meta.author || "—"],
      ["Subject", meta.subject || "—"],
      ["Keywords", meta.keywords || "—"],
      ["Creator", meta.creator || "—"],
      ["Producer", meta.producer || "—"],
      ["Creation Date", meta.creationDate || "—"],
      ["Mod Date", meta.modDate || "—"],
    ];

    let html = `
      <div class="inspect-card">
        <div class="inspect-card-head">METADATA, PERMISSIONS &amp; SECURITY SIGNALS</div>
        <div class="inspect-kv-grid">
          ${summaryPairs
            .map(
              ([k, v]) => `
            <div class="inspect-kv">
              <div class="inspect-kv-k">${escapeHtml(k)}</div>
              <div class="inspect-kv-v">${escapeHtml(v)}</div>
            </div>
          `
            )
            .join("")}
        </div>
      </div>
    `;

    if (Array.isArray(info.fonts_sample) && info.fonts_sample.length) {
      html += `
        <div class="inspect-card">
          <div class="inspect-card-head">EMBEDDED FONTS SAMPLE (${info.fonts_sample.length})</div>
          <div style="padding:8px 10px;display:flex;flex-wrap:wrap;gap:6px">
            ${info.fonts_sample.map((f) => `<span class="mono-badge">${escapeHtml(f)}</span>`).join("")}
          </div>
        </div>
      `;
    }

    if (Array.isArray(info.embedded_files) && info.embedded_files.length) {
      html += `
        <div class="inspect-card">
          <div class="inspect-card-head">EMBEDDED FILES (${info.embedded_files.length})</div>
          <div style="padding:8px 10px;display:flex;flex-wrap:wrap;gap:6px">
            ${info.embedded_files.map((f) => `<span class="flag-pill warn">${escapeHtml(f)}</span>`).join("")}
          </div>
        </div>
      `;
    }

    const bookmarks = info.bookmarks || info.outline || [];
    if (Array.isArray(bookmarks) && bookmarks.length) {
      html += `
        <div class="inspect-card">
          <div class="inspect-card-head">BOOKMARKS / OUTLINE (${bookmarks.length})</div>
          <table class="ide-table">
            <thead><tr><th style="width:60px">Level</th><th>Title</th><th style="width:70px">Page</th></tr></thead>
            <tbody>
              ${bookmarks
                .map((b) => `<tr><td class="mono-dim">${b.level || 1}</td><td>${escapeHtml(b.title || "")}</td><td class="mono-dim">${b.page || "?"}</td></tr>`)
                .join("")}
            </tbody>
          </table>
        </div>
      `;
    }

    const pageSizes = info.page_sizes || info.pages || [];
    if (Array.isArray(pageSizes) && pageSizes.length) {
      html += `
        <div class="inspect-card">
          <div class="inspect-card-head">PAGE GEOMETRY (${pageSizes.length})</div>
          <table class="ide-table">
            <thead><tr><th style="width:70px">Page</th><th>Width (pt)</th><th>Height (pt)</th><th style="width:90px">Rotation</th></tr></thead>
            <tbody>
              ${pageSizes
                .map((p) => `<tr><td class="mono-dim">${p.page}</td><td>${p.width_pt ?? p.width ?? "—"}</td><td>${p.height_pt ?? p.height ?? "—"}</td><td>${p.rotation ?? 0}°</td></tr>`)
                .join("")}
            </tbody>
          </table>
        </div>
      `;
    }

    return html;
  }

  function buildFallbackMcpConfigs() {
    const origin = window.location.origin;
    return {
      antigravity: {
        mcpServers: {
          localpdf: {
            command: "uv",
            args: ["run", "python", "-m", "app.mcp_server"],
            cwd: "c:\\new",
          },
        },
      },
      claude_desktop: {
        mcpServers: {
          localpdf: {
            command: "uv",
            args: ["--directory", "c:\\new", "run", "python", "-m", "app.mcp_server"],
          },
        },
      },
      cursor: {
        mcpServers: {
          localpdf: {
            url: `${origin}/mcp`,
          },
        },
      },
      vscode: {
        servers: {
          localpdf: {
            type: "http",
            url: `${origin}/mcp`,
          },
        },
      },
    };
  }

  function renderMcpSidebarHtml(mcpInfo, mcpOnline) {
    const statusText = mcpOnline ? ((mcpInfo && mcpInfo.status) || "ONLINE").toUpperCase() : "PENDING MOUNT";
    const tools = (mcpInfo && Array.isArray(mcpInfo.tools) ? mcpInfo.tools : []) || [];
    const transports = (mcpInfo && mcpInfo.transports) || {};
    const fmtTransport = (val, fallback) => {
      if (!val) return fallback;
      if (typeof val === "string") return val;
      if (val.url) return val.url;
      if (val.endpoint) return val.endpoint;
      if (val.command) return [val.command, ...(Array.isArray(val.args) ? val.args : [])].join(" ");
      return JSON.stringify(val);
    };
    const stdioStr = fmtTransport(transports.stdio, "uv run python -m app.mcp_server");
    const httpStr = fmtTransport(transports.streamable_http || transports.sse, `${window.location.origin}/mcp`);
    const srvName = (mcpInfo && (mcpInfo.server_name || mcpInfo.name)) || "localpdf-mcp";
    const sdkVer = mcpInfo && mcpInfo.mcp_sdk_version ? ` (SDK ${mcpInfo.mcp_sdk_version})` : "";

    let html = `
      <div class="side-card">
        <div class="side-card-title">
          <span>MCP SERVER</span>
          <span class="mono-badge" style="color:${mcpOnline ? "var(--success)" : "var(--warning)"}">${escapeHtml(statusText)}</span>
        </div>
        <div class="side-kv"><span class="k">Server</span><span class="v" title="${escapeHtml(srvName + sdkVer)}">${escapeHtml(srvName)}</span></div>
        ${mcpInfo && mcpInfo.version ? `<div class="side-kv"><span class="k">Version</span><span class="v">${escapeHtml(mcpInfo.version)}${escapeHtml(sdkVer)}</span></div>` : ""}
        <div class="side-kv"><span class="k">Stdio</span><span class="v" title="${escapeHtml(stdioStr)}">${escapeHtml(stdioStr)}</span></div>
        <div class="side-kv"><span class="k">HTTP</span><span class="v" title="${escapeHtml(httpStr)}">${escapeHtml(httpStr)}</span></div>
        <div class="side-kv"><span class="k">Tools</span><span class="v">${mcpInfo && mcpInfo.tool_count != null ? mcpInfo.tool_count : tools.length}</span></div>
        <div class="mcp-client-grid">
          <button type="button" class="btn-ide-sm" data-mcp-copy="antigravity">Copy Antigravity</button>
          <button type="button" class="btn-ide-sm" data-mcp-copy="claude_desktop">Copy Claude</button>
          <button type="button" class="btn-ide-sm" data-mcp-copy="cursor">Copy Cursor</button>
          <button type="button" class="btn-ide-sm" data-mcp-copy="vscode">Copy VS Code</button>
        </div>
      </div>
    `;

    if (tools.length) {
      html += `<div class="prop-section-label" style="margin:8px 0 4px">REGISTERED MCP TOOLS (${tools.length})</div>`;
      html += tools
        .map((t, idx) => {
          const name = typeof t === "string" ? t : t.name || `tool_${idx}`;
          const desc = typeof t === "string" ? "" : t.description || "";
          const cat = typeof t === "string" ? "" : t.category || "";
          return `
            <button type="button" class="mcp-tool-item" data-mcp-tool-idx="${idx}">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;width:100%">
                <span class="mcp-tool-name">${escapeHtml(name)}</span>
                ${cat ? `<span class="mono-tag">${escapeHtml(cat)}</span>` : ""}
              </div>
              ${desc ? `<span class="mcp-tool-desc">${escapeHtml(desc)}</span>` : ""}
            </button>
          `;
        })
        .join("");
    } else {
      html += `
        <div class="sidebar-placeholder">
          ${mcpOnline ? "No MCP tools reported." : "Waiting for /api/mcp/info endpoint. Click 'Config JSON' above to view client templates."}
        </div>
      `;
    }

    return html;
  }

  global.LocalPDF = global.LocalPDF || {};
  global.LocalPDF.Views = {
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
  };
})(window);
