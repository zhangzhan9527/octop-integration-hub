const state = { items: [], selected: null, detail: null };

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function money(n) {
  return Number(n || 0).toLocaleString("zh-CN");
}

function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    el.hidden = true;
  }, 1800);
}

function renderCrumb() {
  document.getElementById("crumb").innerHTML =
    '<a href="/">首页</a><span>/</span>客户<b> / 客户管理</b>';
}

function renderList() {
  const rows = state.items
    .map((x) => {
      const on = state.selected === x.customer_id ? "on" : "";
      const rate = x.annual_target ? ((x.ytd / x.annual_target) * 100).toFixed(1) : "0.0";
      return `<tr data-id="${esc(x.customer_id)}" class="${on}">
        <td>${esc(x.customer_id)}</td>
        <td class="left">${esc(x.name)}</td>
        <td>${esc(x.owner)}</td>
        <td>${esc(x.region)}</td>
        <td>${esc(x.level)}</td>
        <td>${esc(x.status)}</td>
        <td class="num">${money(x.ytd)}</td>
        <td>${rate}%</td>
        <td>${esc(x.last_visit)}</td>
      </tr>`;
    })
    .join("");
  document.getElementById("listTable").innerHTML = `
    <thead><tr>
      <th>客户编号</th><th>客户名称</th><th>负责人</th><th>区域</th>
      <th>等级</th><th>状态</th><th>YTD</th><th>完成率</th><th>最近拜访</th>
    </tr></thead>
    <tbody>${rows}</tbody>`;
}

function renderDetail(c) {
  if (!c) return;
  document.getElementById("infoTable").innerHTML = `
    <tr><th>客户名称</th><td>${esc(c.name)}</td><th>客户编号</th><td>${esc(c.customer_id)}</td></tr>
    <tr><th>负责人</th><td>${esc(c.owner)}</td><th>区域 / 等级</th><td>${esc(c.region)} / ${esc(c.level)}</td></tr>
    <tr><th>行业</th><td>${esc(c.industry)}</td><th>状态</th><td>${esc(c.status)}</td></tr>
    <tr><th>年目标</th><td class="num">${money(c.annual_target)}</td><th>YTD</th><td class="num">${money(c.ytd)}</td></tr>
    <tr><th>最近拜访</th><td>${esc(c.last_visit)}</td><th>说明</th><td>${esc(c.notes || "—")}</td></tr>`;
  document.getElementById("monthTable").innerHTML = `
    <thead><tr><th>月份</th><th>金额（元）</th></tr></thead>
    <tbody>${(c.months || [])
      .map((x) => `<tr><td>${esc(x.month)}</td><td class="num">${money(x.amount)}</td></tr>`)
      .join("")}</tbody>`;
  document.getElementById("orderTable").innerHTML = `
    <thead><tr><th>订单号</th><th>日期</th><th>金额</th><th>状态</th></tr></thead>
    <tbody>${(c.orders || [])
      .map(
        (x) => `<tr>
          <td>${esc(x.no)}</td><td>${esc(x.date)}</td>
          <td class="num">${money(x.amount)}</td><td>${esc(x.status)}</td>
        </tr>`,
      )
      .join("")}</tbody>`;
}

function openViewer(file) {
  const viewer = document.getElementById("viewer");
  document.getElementById("viewerTitle").textContent = file.title || file.filename || "分析报告";
  const url = file.view_url;
  document.getElementById("viewerOpen").href = url;
  document.getElementById("viewerFrame").src = url;
  viewer.hidden = false;
}

function closeViewer() {
  const viewer = document.getElementById("viewer");
  viewer.hidden = true;
  document.getElementById("viewerFrame").src = "about:blank";
}

function renderResult(r) {
  const mod = document.getElementById("aiMod");
  const body = document.getElementById("aiBody");
  mod.hidden = false;
  const risks = (r.risks || []).map((x) => `<li>${esc(x)}</li>`).join("");
  const sug = ["pass", "review", "reject"].includes(r.suggestion) ? r.suggestion : "review";
  const files = r.files || [];
  const fileHtml = files
    .map(
      (f, i) =>
        `<div class="file-row">报告：<a href="${esc(f.view_url)}" data-file="${i}">${esc(
          f.title || f.filename,
        )}</a>　<button type="button" data-file="${i}">查看报告</button></div>`,
    )
    .join("");
  body.innerHTML = `
    <table class="kv">
      <tr><th>分析结论</th><td><span class="badge ${sug}">${esc(r.suggestion_label || "建议跟进")}</span></td></tr>
      <tr><th>摘要</th><td>${esc(r.summary || "—")}</td></tr>
      <tr><th>风险提示</th><td>${risks ? `<ul class="risks">${risks}</ul>` : "—"}</td></tr>
      <tr><th>判断理由</th><td>${esc(r.reason || "—")}</td></tr>
    </table>
    ${fileHtml || '<p class="err">未拿到可查看的报告文件。</p>'}
    ${r.parse_ok === false ? '<p class="err">结构化字段不完整，报告仍可查看。</p>' : ""}`;
  body.querySelectorAll("[data-file]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      const file = files[Number(el.getAttribute("data-file"))];
      if (file) openViewer(file);
    });
  });
}

async function selectCustomer(id) {
  state.selected = id;
  renderList();
  const res = await fetch(`/api/customers/${encodeURIComponent(id)}`);
  if (!res.ok) {
    toast("加载客户失败");
    return;
  }
  state.detail = await res.json();
  renderDetail(state.detail);
}

async function loadCustomers() {
  const res = await fetch("/api/customers");
  if (!res.ok) throw new Error("load customers");
  const data = await res.json();
  state.items = data.items || [];
  renderList();
  if (state.items[0]) await selectCustomer(state.items[0].customer_id);
}

async function runAnalyze() {
  if (!state.selected) {
    toast("请先选择客户");
    return;
  }
  const btn = document.getElementById("aiBtn");
  const mod = document.getElementById("aiMod");
  const body = document.getElementById("aiBody");
  mod.hidden = false;
  btn.disabled = true;
  body.innerHTML = '<p class="spin">正在生成客户分析报告，可能需要一两分钟…</p>';
  try {
    const res = await fetch(`/api/customers/${encodeURIComponent(state.selected)}/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ customer_id: state.selected }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      body.innerHTML = `<p class="err">${esc(data.detail || res.statusText)}</p>`;
      return;
    }
    renderResult(data);
    const first = (data.files || [])[0];
    if (first) openViewer(first);
  } catch (_) {
    body.innerHTML = '<p class="err">请求失败，请确认 Demo 服务已启动。</p>';
  } finally {
    btn.disabled = false;
  }
}

async function init() {
  renderCrumb();
  document.getElementById("listTable").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (tr) selectCustomer(tr.getAttribute("data-id"));
  });
  document.getElementById("aiBtn").addEventListener("click", runAnalyze);
  document.getElementById("viewerClose").addEventListener("click", closeViewer);
  try {
    const res = await fetch("/api/status");
    if (res.ok) {
      const data = await res.json();
      document.getElementById("aiMode").textContent = data.octop_live ? "已接专家" : "未配账号（本页模拟）";
    }
  } catch (_) {
    document.getElementById("aiMode").textContent = "未配账号（本页模拟）";
  }
  try {
    await loadCustomers();
  } catch (_) {
    toast("客户列表加载失败");
  }
}

init();
