const DATA = {
  report: "data/report.json",
  metrics: "data/metrics.csv",
  coverage: "data/coverage.csv",
  policy: "data/policy_summary.csv",
  lab: "data/lab_primary.json",
  trajectory: "data/trajectory_model.json",
  protocol: "data/protocol.json"
};

const state = {
  report: null,
  metrics: [],
  coverage: [],
  policy: [],
  lab: [],
  trajectory: null,
  protocol: null,
  backend: null,
  datasets: [],
  analyses: [],
  iot: []
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function parseCSV(text) {
  const rows = [];
  let row = [];
  let value = "";
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    const next = text[i + 1];
    if (char === '"' && quoted && next === '"') {
      value += '"';
      i += 1;
    } else if (char === '"') {
      quoted = !quoted;
    } else if (char === "," && !quoted) {
      row.push(value);
      value = "";
    } else if ((char === "\n" || char === "\r") && !quoted) {
      if (char === "\r" && next === "\n") i += 1;
      row.push(value);
      if (row.some((cell) => cell !== "")) rows.push(row);
      row = [];
      value = "";
    } else {
      value += char;
    }
  }
  if (value || row.length) {
    row.push(value);
    rows.push(row);
  }
  const headers = rows.shift() || [];
  return rows.map((cells) => Object.fromEntries(headers.map((header, index) => [header, cells[index] ?? ""])));
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function fmt(value, digits = 0) {
  return number(value).toLocaleString("zh-Hant", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

function signed(value, digits = 1) {
  const parsed = number(value);
  return `${parsed >= 0 ? "+" : ""}${fmt(parsed, digits)}`;
}

async function loadData() {
  const [report, metrics, coverage, policy, lab, trajectory, protocol] = await Promise.all([
    fetch(DATA.report).then((response) => response.json()),
    fetch(DATA.metrics).then((response) => response.text()).then(parseCSV),
    fetch(DATA.coverage).then((response) => response.text()).then(parseCSV),
    fetch(DATA.policy).then((response) => response.text()).then(parseCSV),
    fetch(DATA.lab).then((response) => response.json()),
    fetch(DATA.trajectory).then((response) => response.json()),
    fetch(DATA.protocol).then((response) => response.json())
  ]);
  Object.assign(state, { report, metrics, coverage, policy, lab, trajectory, protocol });
  renderReportNumbers();
  renderCoverage();
  renderModels();
  renderTrajectory();
  renderLabEvidence();
  renderPolicy();
}

async function apiRequest(path, options = {}) {
  const response = await fetch(path, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `API ${response.status}`);
  return payload;
}

async function loadBackendData() {
  const payload = await apiRequest("/api/dashboard");
  state.backend = payload.backend;
  state.datasets = payload.datasets || [];
  state.analyses = payload.analyses || [];
  state.iot = payload.iot_observations || [];
  renderBackendStatus(true);
  renderDatasets();
  renderAnalysisOptions();
  renderAnalysisHistory();
  renderIotFeed();
}

function renderBackendStatus(online, message = "") {
  const status = $("#backend-status");
  const mode = $("#backend-mode");
  if (!status) return;
  status.textContent = online ? "API ONLINE" : "快照模式";
  status.className = `status-chip ${online ? "status-chip--green" : "status-chip--warning"}`;
  if (mode) mode.textContent = online ? `${state.backend?.mode || "local SQLite"} · tenant ${state.backend?.tenant_id || "default"}` : message || "FastAPI 未啟動";
}

function tenantHeaders() {
  return { "X-Tenant-ID": $("#tenant-id")?.value?.trim() || "default" };
}

function renderDatasets() {
  const host = $("#dataset-list");
  if (!host) return;
  if (!state.datasets.length) {
    host.innerHTML = '<p class="empty-state">尚未有上傳資料集。請選擇 CSV 或 Excel 開始。</p>';
    return;
  }
  host.innerHTML = state.datasets.map((dataset) => `<button class="dataset-row" type="button" data-dataset-id="${dataset.id}">
    <span><strong>${dataset.filename}</strong><small>${dataset.file_type.toUpperCase()} · ${fmt(dataset.row_count)} rows</small></span>
    <span class="mono">${dataset.id}</span>
  </button>`).join("");
  $$(".dataset-row", host).forEach((row) => row.addEventListener("click", () => {
    const select = $("#analysis-dataset");
    if (select) { select.value = row.dataset.datasetId; select.focus(); }
  }));
}

function renderAnalysisOptions() {
  const select = $("#analysis-dataset");
  if (!select) return;
  const current = select.value;
  select.innerHTML = state.datasets.length
    ? state.datasets.map((dataset) => `<option value="${dataset.id}">${dataset.filename} · ${fmt(dataset.row_count)} rows</option>`).join("")
    : '<option value="">請先上傳資料</option>';
  if (state.datasets.some((dataset) => dataset.id === current)) select.value = current;
}

function renderAnalysisHistory() {
  const host = $("#analysis-output");
  const latest = state.analyses[0];
  if (!host || !latest) return;
  renderAnalysisResult(latest);
}

function renderAnalysisResult(run) {
  const host = $("#analysis-output");
  if (!host) return;
  const summary = run.result?.summary || {};
  const prediction = run.result?.prediction;
  const metrics = prediction?.metrics || {};
  const metricCards = prediction?.status === "READY"
    ? Object.entries(metrics).map(([key, value]) => `<div class="analysis-metric"><span>${key}</span><strong>${fmt(value, 3)}</strong></div>`).join("")
    : `<p class="field-help">${prediction?.reason || run.result?.message || "未執行預測"}</p>`;
  host.innerHTML = `<div class="analysis-header"><span class="status-chip status-chip--green">${run.status}</span><span class="mono">${run.id}</span></div>
    <div class="analysis-stats"><div><span>Rows</span><strong>${fmt(summary.rows)}</strong></div><div><span>Columns</span><strong>${fmt(summary.columns)}</strong></div><div><span>Missing cells</span><strong>${fmt((summary.missing || []).reduce((total, row) => total + number(row.missing), 0))}</strong></div></div>
    ${prediction?.status === "READY" ? `<div class="analysis-metrics"><p class="eyebrow">Baseline prediction · ${prediction.model_type}</p>${metricCards}</div>` : metricCards}
    <p class="table-note">${run.result?.message || "已完成分析"}</p>`;
}

function renderIotFeed() {
  const host = $("#iot-feed");
  if (!host) return;
  if (!state.iot.length) { host.innerHTML = '<p class="empty-state">尚未收到 IoT 觀測。</p>'; return; }
  host.innerHTML = state.iot.slice(0, 5).map((row) => `<div class="iot-row"><span><strong>${row.device_id}</strong><small>${row.farm_id || "-"} / ${row.pond_id || "-"}</small></span><span class="mono">${new Date(row.observed_at).toLocaleString("zh-Hant")}</span></div>`).join("");
}

async function refreshBackendData() {
  try {
    await loadBackendData();
  } catch (error) {
    renderBackendStatus(false, error.message);
  }
}

function setupDataCenter() {
  $("#refresh-datasets")?.addEventListener("click", refreshBackendData);
  $("#upload-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = $("#upload-status");
    const file = $("#data-file")?.files?.[0];
    if (!file) return;
    status.textContent = "上傳與檢查中…";
    const form = new FormData();
    form.append("file", file);
    try {
      const payload = await apiRequest("/api/upload_data", { method: "POST", headers: tenantHeaders(), body: form });
      status.textContent = `完成：${fmt(payload.dataset.row_count)} 筆，${payload.validation.missing_cells} 個缺值儲存格。`;
      await refreshBackendData();
    } catch (error) {
      status.textContent = `上傳失敗：${error.message}`;
    }
  });
  $("#analysis-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = $("#analysis-status");
    const datasetId = $("#analysis-dataset")?.value;
    if (!datasetId) { status.textContent = "請先選擇資料集。"; return; }
    status.textContent = "統計與預測執行中…";
    try {
      const featureText = $("#analysis-features")?.value || "";
      const result = await apiRequest("/api/analyze", {
        method: "POST", headers: { ...tenantHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ dataset_id: datasetId, target_column: $("#analysis-target")?.value || null, feature_columns: featureText.split(",").map((item) => item.trim()).filter(Boolean) })
      });
      renderAnalysisResult(result);
      status.textContent = "分析完成，結果已寫入 SQLite。";
      await refreshBackendData();
    } catch (error) { status.textContent = `分析失敗：${error.message}`; }
  });
  $("#iot-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = $("#iot-status");
    status.textContent = "寫入中…";
    let values;
    try { values = JSON.parse($("#iot-values").value); } catch { status.textContent = "感測值必須是合法 JSON。"; return; }
    try {
      await apiRequest("/api/iot/observations", {
        method: "POST", headers: { ...tenantHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ device_id: $("#iot-device").value, farm_id: $("#iot-farm").value || null, pond_id: $("#iot-pond").value || null, observed_at: new Date().toISOString(), values })
      });
      status.textContent = "感測觀測已寫入 SQLite。";
      await refreshBackendData();
    } catch (error) { status.textContent = `寫入失敗：${error.message}`; }
  });
}

function renderReportNumbers() {
  $$('[data-report="field_windows"]').forEach((node) => { node.textContent = fmt(state.report.field_windows); });
  $$('[data-report="trajectory_eligible"]').forEach((node) => { node.textContent = fmt(state.report.trajectory_eligible); });
}

function renderCoverage() {
  const host = $("#coverage-chart");
  if (!host) return;
  host.innerHTML = state.coverage.map((row) => {
    const denominator = Math.max(number(row.at_risk), 1);
    const values = [
      { key: "A", value: number(row.input_A), className: "coverage-bar--a" },
      { key: "B", value: number(row.input_B), className: "coverage-bar--b" },
      { key: "C", value: number(row.input_C), className: "coverage-bar--c" }
    ];
    return `<div class="coverage-group">
      <div class="coverage-bars">${values.map((item) => `<div class="coverage-bar ${item.className}" style="height:${(item.value / denominator) * 100}%"><span>${Math.round((item.value / denominator) * 100)}%</span></div>`).join("")}</div>
      <span class="coverage-group-label">${row.partition === "development" ? "開發" : row.partition === "later_cycle" ? "較晚週期" : "新場域"}</span>
    </div>`;
  }).join("");
}

function selectedMetric() {
  const partition = $("#partition-filter")?.value || "development_nested_oof";
  const tier = $("#tier-filter")?.value || "A";
  return state.metrics.find((row) => row.cohort === "ABCE_pair" && row.partition === partition && row.tier === tier) ||
    state.metrics.find((row) => row.partition === partition && row.tier === tier);
}

function renderModels() {
  const row = selectedMetric();
  const bars = $("#model-bars");
  const body = $("#model-table-body");
  if (!row || !bars || !body) return;
  const values = [
    { label: "AUC", value: number(row.auc), className: "" },
    { label: "AP", value: number(row.ap), className: "model-bar-fill--second" }
  ];
  bars.innerHTML = values.map((item) => `<div class="model-bar-row"><span class="model-bar-label">${item.label}</span><div class="model-bar-track"><div class="model-bar-fill ${item.className}" style="width:${Math.max(0, Math.min(item.value, 1)) * 100}%"></div></div><span class="model-bar-value">${fmt(item.value, 3)}</span></div>`).join("");
  body.innerHTML = [
    ["Brier score", row.brier, "lower is better"],
    ["AUROC", row.auc, "ranking"],
    ["Average precision", row.ap, "ranking"],
    ["Log loss", row.log_loss, "lower is better"]
  ].map(([label, value, note]) => `<tr><td>${label}</td><td><strong>${fmt(value, 3)}</strong><br><small>${note}</small></td><td>${fmt(row.n)}</td><td>${fmt(row.events)}</td></tr>`).join("");
  $("#model-chart-title").textContent = `${row.tier} 層級 · ${row.partition === "development_nested_oof" ? "開發 OOF" : row.partition === "later_cycle" ? "較晚週期" : "新場域"}`;
  const origin = $("#model-origin");
  if (origin) origin.textContent = row.origin;
}

function renderTrajectory() {
  const svg = $("#trajectory-chart");
  if (!svg || !state.trajectory) return;
  const labels = ["T0", "E48", "R6", "R24", "R72"];
  const series = ["A", "R", "S"];
  const values = series.flatMap((key) => labels.map((label) => number(state.trajectory.params_delta_pp[key][label])));
  const min = Math.min(-12, Math.floor(Math.min(...values) - 1));
  const max = Math.max(2, Math.ceil(Math.max(...values) + 1));
  const width = 760;
  const height = 300;
  const chartLeft = 46;
  const chartRight = 735;
  const chartTop = 22;
  const chartBottom = 250;
  const x = (index) => chartLeft + ((chartRight - chartLeft) * index) / (labels.length - 1);
  const y = (value) => chartTop + ((max - value) / (max - min)) * (chartBottom - chartTop);
  const ticks = [max, 0, min].map((value) => `<line class="trajectory-grid" x1="${chartLeft}" x2="${chartRight}" y1="${y(value)}" y2="${y(value)}"></line><text class="trajectory-axis" x="0" y="${y(value) + 4}">${value}</text>`).join("");
  const xLabels = labels.map((label, index) => `<text class="trajectory-axis" text-anchor="middle" x="${x(index)}" y="${chartBottom + 28}">${label}</text>`).join("");
  const paths = series.map((key) => {
    const points = labels.map((label, index) => `${x(index)},${y(number(state.trajectory.params_delta_pp[key][label]))}`).join(" ");
    const dots = labels.map((label, index) => `<circle class="trajectory-point trajectory-point--${key}" cx="${x(index)}" cy="${y(number(state.trajectory.params_delta_pp[key][label]))}" r="5"></circle>`).join("");
    return `<polyline class="trajectory-line trajectory-line--${key}" points="${points}"></polyline>${dots}`;
  }).join("");
  svg.innerHTML = `${ticks}${xLabels}${paths}`;
}

function renderLabEvidence() {
  const host = $("#effect-compare");
  if (!host) return;
  const rows = state.lab.filter((row) => row.time === "R24");
  host.innerHTML = rows.map((row) => `<div class="effect-row"><div class="effect-cell ${number(row.effect) < 0 ? "effect-cell--negative" : ""}"><span>${row.split === "lab_development" ? "Development" : "Validation"}</span><strong>${signed(row.effect)} pp</strong><small>${fmt(row.n_tanks)} tanks · CI ${signed(row.ci_low)} to ${signed(row.ci_high)}</small></div><div class="effect-cell"><span>Permutation p</span><strong>${fmt(row.p_randomization, 3)}</strong><small>status / ${row.status}</small></div></div>`).join("");
}

function renderPolicy() {
  const host = $("#policy-table");
  if (!host) return;
  const headers = ["分割", "策略", "服務", "已警示", "漏報含拒判"];
  const header = `<div class="policy-row">${headers.map((label) => `<span>${label}</span>`).join("")}</div>`;
  const rows = state.policy.map((row) => `<div class="policy-row"><span>${row.partition === "later_cycle" ? "較晚週期" : "新場域"} / ${row.policy === "A_only" ? "A only" : "含軌跡"}</span><span>${fmt(row.served)} / ${fmt(row.at_risk)}</span><span>${fmt(row.alerted_event_windows)}</span><span>${fmt(row.missed_including_reject)}</span></div>`).join("");
  host.innerHTML = header + rows;
}

function setupNavigation() {
  const toggle = $(".nav__toggle");
  const menu = $("#mobile-menu");
  if (!toggle || !menu) return;
  toggle.addEventListener("click", () => {
    const open = toggle.getAttribute("aria-expanded") === "true";
    toggle.setAttribute("aria-expanded", String(!open));
    toggle.setAttribute("aria-label", open ? "開啟導覽" : "關閉導覽");
    menu.hidden = open;
  });
  $$("a", menu).forEach((link) => link.addEventListener("click", () => {
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", "開啟導覽");
    menu.hidden = true;
  }));
  [$("#partition-filter"), $("#tier-filter")].forEach((select) => select?.addEventListener("change", renderModels));
  setupDataCenter();
}

function setupReveal() {
  const hero = $(".hero[data-enter]");
  if (!hero) return;
  requestAnimationFrame(() => hero.classList.add("is-visible"));
}

function setupAnchorStatus() {
  const region = $("#live-region");
  $$("a[href^='#']").forEach((link) => link.addEventListener("click", () => {
    const target = document.querySelector(link.getAttribute("href"));
    if (target && region) region.textContent = `已移至${target.querySelector("h2")?.textContent || "資料區段"}`;
  }));
}

document.addEventListener("DOMContentLoaded", () => {
  setupNavigation();
  setupReveal();
  setupAnchorStatus();
  loadData().catch((error) => {
    console.error("Unable to load research snapshot", error);
    const region = $("#live-region");
    if (region) region.textContent = "研究快照資料載入失敗，請用本機 HTTP server 開啟平台。";
  });
  refreshBackendData();
});
