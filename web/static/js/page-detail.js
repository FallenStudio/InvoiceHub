const detailReturnToken = new URLSearchParams(location.search).get("selection_return");
let detailSource = null;
try {
  if (detailReturnToken) {
    const saved = JSON.parse(sessionStorage.getItem(`invoicehub.summary-return.${detailReturnToken}`) || "null");
    if (saved && Date.now() - saved.created_at <= 30 * 60 * 1000) detailSource = saved.source;
    const query = new URLSearchParams({ selection_return: detailReturnToken });
    if (new URLSearchParams(location.search).get("no_skin") === "1") query.set("no_skin", "1");
    document.getElementById("detailBackBtn").href = `/?${query}`;
  }
} catch (_error) { /* Invalid return state cannot authorize a different source. */ }
document.getElementById("detailBackBtn")?.addEventListener("click", (event) => {
  if (!detailReturnToken && document.referrer && new URL(document.referrer).origin === location.origin) {
    event.preventDefault(); history.back();
  }
});

const detailKey = decodeURIComponent(location.pathname.split("/").pop() || "");
const detailRefs = {
  path: document.getElementById("detailPath"),
  banner: document.getElementById("detailBanner"),
  summary: document.getElementById("detailSummary"),
  sourceMeta: document.getElementById("sourceMeta"),
  costBreakdown: document.getElementById("detailCostBreakdown"),
  costMeta: document.getElementById("detailCostMeta"),
  form: document.getElementById("manualForm"),
  invoiceType: document.getElementById("manualInvoiceType"),
  businessType: document.getElementById("manualBusinessType"),
  seller: document.getElementById("manualSeller"),
  buyer: document.getElementById("manualBuyer"),
  amount: document.getElementById("manualAmount"),
  pretax: document.getElementById("manualPretax"),
  tax: document.getElementById("manualTax"),
  number: document.getElementById("manualNumber"),
  date: document.getElementById("manualDate"),
  taxRate: document.getElementById("manualTaxRate"),
  openBtn: document.getElementById("openSourceBtn"),
  openLocationBtn: document.getElementById("openSourceLocationBtn"),
  saveBtn: document.getElementById("saveManualBtn"),
  resetBtn: document.getElementById("resetManualBtn"),
};
let detailPayload = null;

function detailNumber(value, decimals = 2) {
  if (value === null || value === undefined || value === "") return "--";
  const number = Number(value);
  if (!Number.isFinite(number)) return "--";
  return number.toLocaleString("zh-CN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

function detailText(value) {
  return value === null || value === undefined || value === "" ? "--" : String(value);
}

function detailTextCell(value, extraClass = "") {
  const text = detailText(value);
  return `<span class="detail-cost-text ${extraClass}" title="${app.escapeHtml(text)}">${app.escapeHtml(text)}</span>`;
}

function detailNumberCell(value, decimals = 2) {
  return `<span class="detail-cost-number">${app.escapeHtml(detailNumber(value, decimals))}</span>`;
}

function detailCostMetric(label, value, decimals) {
  return `
    <div class="detail-cost-metric">
      <span>${app.escapeHtml(label)}</span>
      <strong>${app.escapeHtml(detailNumber(value, decimals))}</strong>
    </div>
  `;
}

function detailCostMatchLabel(strategy) {
  if (strategy === "invoice_number") return "发票号匹配";
  if (strategy === "source_file") return "源文件匹配";
  return "未匹配";
}

function detailClassificationMeta(value) {
  const normalized = String(value || "").trim();
  if (normalized === "ok") return { label: "已识别", tone: "success" };
  if (normalized === "conflict") return { label: "冲突", tone: "danger" };
  return { label: "待核对", tone: "warning" };
}

function renderCostBreakdown(breakdown = {}) {
  const projects = Array.isArray(breakdown.projects) ? breakdown.projects : [];
  if (detailRefs.costMeta) {
    const countText = projects.length ? `${detailCostMatchLabel(breakdown.match_strategy)}，${breakdown.detail_count || 0} 条明细` : "当前发票暂无匹配成本明细";
    detailRefs.costMeta.textContent = countText;
  }
  if (!detailRefs.costBreakdown) return;
  if (!projects.length) {
    detailRefs.costBreakdown.innerHTML = `<div class="detail-cost-empty">暂无本票成本明细</div>`;
    return;
  }
  detailRefs.costBreakdown.innerHTML = projects.map((project) => {
    const projectName = project.display_project_name || project.project_name || "未识别项目";
    const specs = Array.isArray(project.specs) ? project.specs : [];
    const rows = specs.length
      ? specs.map((spec) => `
        <tr>
          <td>${detailTextCell(spec.specification, "detail-cost-spec")}</td>
          <td>${detailTextCell(spec.unit, "detail-cost-unit")}</td>
          <td>${detailNumberCell(spec.quantity_total, 3)}</td>
          <td>${detailNumberCell(spec.arithmetic_average_unit_price_pretax, 2)}</td>
          <td>${detailNumberCell(spec.arithmetic_average_unit_price_with_tax, 2)}</td>
          <td>${detailNumberCell(spec.weighted_average_unit_price_pretax, 2)}</td>
          <td>${detailNumberCell(spec.weighted_average_unit_price_with_tax, 2)}</td>
        </tr>
      `).join("")
      : `<tr><td colspan="7">暂无规格明细</td></tr>`;
    return `
      <article class="detail-cost-project">
        <div class="detail-cost-project-head">
          <strong class="detail-cost-name" title="${app.escapeHtml(projectName)}">${app.escapeHtml(projectName)}</strong>
          <span class="detail-cost-count">${specs.length} 个规格</span>
        </div>
        <div class="detail-cost-metrics">
          ${detailCostMetric("数量合计", project.quantity_total, 3)}
          ${detailCostMetric("除税总计", project.amount_pretax_total, 2)}
          ${detailCostMetric("价税合计", project.total_with_tax, 2)}
        </div>
        <div class="detail-cost-scroll">
          <table class="data-table detail-cost-table">
            <thead>
              <tr>
                <th>规格型号</th>
                <th>单位</th>
                <th>数量</th>
                <th>算术均价(除税)</th>
                <th>算术均价(含税)</th>
                <th>加权均价(除税)</th>
                <th>加权均价(含税)</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </article>
    `;
  }).join("");
}

function renderDetail(payload) {
  detailPayload = payload;
  const item = payload.invoice || payload.item || {};
  detailRefs.path.textContent = item.file_path || item.source_path || "--";
  detailRefs.path.title = item.file_path || item.source_path || "";
  if (detailRefs.invoiceType) detailRefs.invoiceType.value = item.invoice_type || "";
  if (detailRefs.businessType) detailRefs.businessType.value = item.business_type || "";
  detailRefs.seller.value = item.seller || "";
  if (detailRefs.buyer) detailRefs.buyer.value = item.buyer || "";
  detailRefs.amount.value = item.amount || "";
  if (detailRefs.pretax) detailRefs.pretax.value = item.pretax_amount || "";
  if (detailRefs.tax) detailRefs.tax.value = item.tax_amount || "";
  detailRefs.number.value = item.invoice_number || "";
  if (detailRefs.date) detailRefs.date.value = item.invoice_date || "";
  if (detailRefs.taxRate) detailRefs.taxRate.value = item.tax_rate || "";
  if (detailRefs.resetBtn) detailRefs.resetBtn.hidden = !item.has_manual_override;
  const classification = detailClassificationMeta(item.classification_status);
  const reasons = Array.isArray(item.review_reasons) ? item.review_reasons : [];
  const ledgerWarnings = Array.isArray(item.ledger_warnings) ? item.ledger_warnings : [];
  const cards = [
    ["销售方", item.seller || "--", "seller"],
    ["购买方", item.buyer || "--", "buyer"],
    ["发票号码", item.invoice_number || "--", "number"],
    ["发票大类", item.invoice_type || "--", "invoice_type"],
    ["特定业务类型", item.business_type || "--", "business_type"],
    ["类型识别状态", app.statusPill(classification.label, classification.tone), "classification_status"],
    ["类型识别说明", item.classification_issue || "无", "classification_issue"],
    ["开票金额", item.amount || "--", "amount"],
    ["税额", item.tax_amount || "--", "tax"],
    ["除税价", item.pretax_amount || "--", "pretax"],
    ["税率", item.tax_rate || "--", "rate"],
    ["汇总状态", app.statusPill(item.status || "--", app.toneFromStatus(item.status || "")), reasons.join("；") || ledgerWarnings.join("；") || "status"],
    ["手改状态", item.has_manual_override ? app.statusPill("已手改", "warning") : app.statusPill("原始识别", "muted"), "manual"],
  ];
  detailRefs.summary.innerHTML = cards.map(([label, value, meta]) => `<div class="stat-card"><span>${app.escapeHtml(label)}</span><strong>${String(value).startsWith("<span") ? value : app.escapeHtml(value)}</strong><small>${app.escapeHtml(meta)}</small></div>`).join("");
  detailRefs.sourceMeta.innerHTML = `
    <div><dt>源文件路径</dt><dd class="path-cell" tabindex="0" title="${app.escapeHtml(item.file_path || item.source_path || "")}">${app.escapeHtml(item.file_path || item.source_path || "--")}</dd></div>
    <div><dt>文件名</dt><dd>${app.escapeHtml(item.file_name || item.source_file || "--")}</dd></div>
    <div><dt>文件存在</dt><dd>${item.source_exists ? "是" : "否"}</dd></div>
    <div><dt>文件大小</dt><dd>${app.escapeHtml(app.formatBytes(item.source_size_bytes))}</dd></div>
    <div><dt>最后修改</dt><dd>${app.escapeHtml(item.source_modified_at || "--")}</dd></div>
    <div><dt>汇总来源</dt><dd>${app.escapeHtml(payload.snapshot?.source_label || "--")}</dd></div>
  `;
  renderCostBreakdown(payload.cost_breakdown || item.cost_breakdown || {});
}

async function loadDetail() {
  if (detailReturnToken && !detailSource) throw new Error("返回记录已过期，请返回首页重新选择来源发票。");
  const query = detailSource ? `?${new URLSearchParams({ target_id: detailSource.target_id, source_path: detailSource.source_path })}` : "";
  renderDetail(await app.api(`/api/v1/invoices/${encodeURIComponent(detailKey)}${query}`));
}

detailRefs.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  app.setBusy(detailRefs.saveBtn, true, "保存中...");
  try {
    const item = detailPayload?.invoice || detailPayload?.item || {};
    const fields = {
      "发票类型": detailRefs.invoiceType ? detailRefs.invoiceType.value : (item.invoice_type || ""),
      "特定业务类型": detailRefs.businessType ? detailRefs.businessType.value : (item.business_type || ""),
      "销售方": detailRefs.seller.value,
      "购买方": detailRefs.buyer ? detailRefs.buyer.value : (item.buyer || ""),
      "开票金额": detailRefs.amount.value,
      "除税价": detailRefs.pretax ? detailRefs.pretax.value : (item.pretax_amount || ""),
      "税金": detailRefs.tax ? detailRefs.tax.value : (item.tax_amount || ""),
      "发票号码": detailRefs.number.value,
      "开票时间": detailRefs.date ? detailRefs.date.value : (item.invoice_date || ""),
      "税率": detailRefs.taxRate ? detailRefs.taxRate.value : (item.tax_rate || ""),
    };
    await app.api(`/api/v1/invoices/${encodeURIComponent(detailKey)}/manual-fields`, {
      method: "PATCH",
      body: { fields, source_path: item.source_path || item.file_path || "" },
    });
    await loadDetail();
    app.setBanner(detailRefs.banner, "success", "手工修订已保存");
  } catch (error) {
    app.setBanner(detailRefs.banner, "danger", error.message || "保存失败");
  } finally {
    app.setBusy(detailRefs.saveBtn, false);
  }
});

detailRefs.resetBtn?.addEventListener("click", async () => {
  app.setBusy(detailRefs.resetBtn, true, "恢复中...");
  try {
    const item = detailPayload?.invoice || detailPayload?.item || {};
    await app.api(`/api/v1/invoices/${encodeURIComponent(detailKey)}/manual-fields`, {
      method: "PATCH",
      body: { reset: true, source_path: item.source_path || item.file_path || "" },
    });
    await loadDetail();
    app.setBanner(detailRefs.banner, "success", "已恢复原始识别结果");
  } catch (error) {
    app.setBanner(detailRefs.banner, "danger", error.message || "恢复失败");
  } finally {
    app.setBusy(detailRefs.resetBtn, false);
  }
});
async function runOpenAction(button, url, successText, displayField) {
  app.setBusy(button, true, "打开中...");
  try {
    const payload = await app.api(url, { method: "POST", body: {} });
    const displayValue = displayField ? payload[displayField] : "";
    app.setBanner(detailRefs.banner, payload.ok ? "success" : "warning", displayValue || payload.message || successText);
  } catch (error) {
    app.setBanner(detailRefs.banner, "danger", error.message);
  } finally {
    app.setBusy(button, false);
  }
}

detailRefs.openBtn.addEventListener("click", () => {
  runOpenAction(detailRefs.openBtn, `/api/v1/invoices/${encodeURIComponent(detailKey)}/open-file`, "已请求打开文件", "file_name");
});

detailRefs.openLocationBtn.addEventListener("click", () => {
  runOpenAction(detailRefs.openLocationBtn, `/api/v1/invoices/${encodeURIComponent(detailKey)}/open-location`, "已请求打开文件所在位置", "folder_path");
});

loadDetail().catch((error) => app.setBanner(detailRefs.banner, "danger", error.message));
