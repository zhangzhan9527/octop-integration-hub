const PAGE = {
  crumb: ["首页", "报销", "访客报销"],
  title: "SMCBX2026100014_访客报销_谭林_2026-10-22",
  status: "已办结",
  barcode: "SMCBX2026100014",
  actions: ["打印报销单", "产品线费用分析", "传阅", "查看预算", "关联配置", "废弃"],
  info: {
    标题: "SMCBX2026100014_访客报销_谭林_2026-10-22",
    报销人: "谭林",
    费用归属公司: "深圳市芯智云信息技术有限公司",
    费用归属成本中心: "开发组",
    原币: "人民币",
    区域: "深圳",
    费用归属期: "2026-10",
    说明: "1111",
    关联文档: "SMC2026100002_ces_向岚超_2026-10-15",
    附件: "加载中…",
    是否计提: "否",
    是否冲销计提: "否",
  },
  expenses: [
    {
      seq: 1,
      report_no: "VK202610-0121",
      type: "交际费用-其他",
      cost_center: "开发组",
      date: "2026-10-22",
      apply: 11,
      invoice_no: "",
      approved: 11,
      tax: 0,
      net: 11,
      product_line: "APN-A",
      usage: "拜访绍兴中科通信设备有限公司",
      budget: "ok",
    },
    {
      seq: 2,
      report_no: "VK202610-0121",
      type: "国内差旅费-住宿费",
      cost_center: "开发组",
      date: "2026-10-22",
      apply: 1,
      invoice_no: "",
      approved: 1,
      tax: 0,
      net: 1,
      product_line: "APN-A",
      usage: "",
      budget: "ok",
    },
    {
      seq: 3,
      report_no: "VK202610-0121",
      type: "汽车费-停车费",
      cost_center: "开发组",
      date: "2026-10-22",
      apply: 1,
      invoice_no: "",
      approved: 1,
      tax: 0,
      net: 1,
      product_line: "APN-A",
      usage: "",
      budget: "off",
    },
  ],
  totals: { apply: 13, approved: 13, tax: 0, net: 13 },
  payments: [
    {
      seq: 1,
      name: "谭林",
      bank: "浦发银行深圳科技园支行",
      account: "6217****6824",
      currency: "人民币",
      amount: 13,
    },
  ],
  records: [
    {
      time: "2026-10-22 09:55",
      node: "起草节点",
      actor: "谭林",
      action: "提交文档",
      comment: "",
      scope: "全部",
    },
    {
      time: "2026-10-22 09:55",
      node: "报销人确认",
      actor: "谭林",
      action: "身份重复跳过：\"谭林\"",
      comment: "耗时1秒",
      scope: "全部",
    },
    {
      time: "2026-10-22 09:55",
      node: "结束节点",
      actor: "系统",
      action: "结束流程",
      comment: "",
      scope: "全部",
    },
  ],
  duration: "总耗时14秒，比99.4%的同类申请快。",
};

function money(n) {
  return Number(n).toFixed(2);
}

function billPayload() {
  return {
    bill_no: PAGE.barcode,
    title: PAGE.title,
    applicant: PAGE.info.报销人,
    company: PAGE.info.费用归属公司,
    cost_center: PAGE.info.费用归属成本中心,
    currency: PAGE.info.原币,
    region: PAGE.info.区域,
    period: PAGE.info.费用归属期,
    remark: PAGE.info.说明,
    related_doc: PAGE.info.关联文档,
    attachments:
      PAGE.info.附件 && PAGE.info.附件 !== "暂无附件" && PAGE.info.附件 !== "加载中…"
        ? PAGE.info.附件.split("、")
        : [],
    total: PAGE.totals.apply,
    lines: PAGE.expenses.map((x) => ({
      date: x.date,
      item: x.type,
      amount: x.apply,
      approved: x.approved,
      tax: x.tax,
      net: x.net,
      product_line: x.product_line,
      usage: x.usage,
      report_no: x.report_no,
      cost_center: x.cost_center,
      invoice: x.invoice_no || "无",
    })),
  };
}

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    el.hidden = true;
  }, 1800);
}

function drawBarcode(text) {
  const svg = document.getElementById("barcode");
  const w = 168;
  const h = 36;
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  let html = `<rect width="${w}" height="${h}" fill="#fff"/>`;
  let x = 4;
  const seed = [...text].reduce((a, c) => a + c.charCodeAt(0), 0);
  for (let i = 0; i < 56 && x < w - 4; i++) {
    const on = ((seed * (i + 3)) % 7) > 2;
    const bw = 1 + ((seed + i * 5) % 3);
    if (on) html += `<rect x="${x}" y="2" width="${bw}" height="${h - 4}" fill="#111"/>`;
    x += bw + 1;
  }
  svg.innerHTML = html;
}

function renderHead() {
  document.getElementById("crumb").innerHTML = PAGE.crumb
    .map((x, i) => {
      if (i === 0) return `<a href="/">${x}</a>`;
      if (i === PAGE.crumb.length - 1) return `<b>${x}</b>`;
      return x;
    })
    .join("<span>&gt;</span>");
  const bar = document.getElementById("toolbar");
  bar.innerHTML = PAGE.actions
    .map((name) => `<button type="button" data-act="${name}">${name}</button>`)
    .join("") +
    `<button type="button" class="primary" id="aiBtn">智能分析</button>`;
  bar.querySelectorAll("[data-act]").forEach((btn) => {
    btn.addEventListener("click", () => toast(`已模拟：${btn.dataset.act}（演示页不提交）`));
  });
  document.getElementById("docTitle").textContent = PAGE.title;
  document.getElementById("barcodeNo").textContent = PAGE.barcode;
  drawBarcode(PAGE.barcode);
}

function renderInfo() {
  const pairs = Object.entries(PAGE.info);
  let html = "";
  for (let i = 0; i < pairs.length; i += 2) {
    const [k1, v1] = pairs[i];
    const next = pairs[i + 1];
    html += `<tr><th>${k1}</th><td>${v1}</td>`;
    if (next) html += `<th>${next[0]}</th><td>${next[1]}</td>`;
    html += "</tr>";
  }
  document.getElementById("infoTable").innerHTML = html;
}

function renderExpenses() {
  const heads = [
    "序号",
    "报告单号",
    "费用类型",
    "成本中心",
    "发生日期",
    "原币申报金额",
    "发票号码",
    "核准金额（原币）",
    "税额",
    "不含税金额",
    "产品线",
    "用途（摘要）",
    "预算信息",
  ];
  const rows = PAGE.expenses
    .map((x) => {
      const bud =
        x.budget === "ok"
          ? '<span class="bud-ok">● 可用</span>'
          : '<span class="bud-off">● 未占用</span>';
      return `<tr>
        <td>${x.seq}</td>
        <td>${x.report_no}</td>
        <td class="left">${x.type}</td>
        <td>${x.cost_center}</td>
        <td>${x.date}</td>
        <td class="num">${money(x.apply)}</td>
        <td>${x.invoice_no || ""}</td>
        <td class="num">${money(x.approved)}</td>
        <td class="num">${money(x.tax)}</td>
        <td class="num">${money(x.net)}</td>
        <td>${x.product_line}</td>
        <td class="left">${x.usage || ""}</td>
        <td>${bud}</td>
      </tr>`;
    })
    .join("");
  document.getElementById("expenseTable").innerHTML = `
    <thead><tr>${heads.map((h) => `<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${rows}</tbody>`;
  document.getElementById("expenseTable").classList.add("wide");
  document.getElementById("sumTable").innerHTML = `
    <tr>
      <th>合计申请金额（原币）</th><td class="num">${money(PAGE.totals.apply)}</td>
      <th>核准金额合计（原币）</th><td class="num">${money(PAGE.totals.approved)}</td>
    </tr>
    <tr>
      <th>税额合计</th><td class="num">${money(PAGE.totals.tax)}</td>
      <th>不含税金额合计</th><td class="num">${money(PAGE.totals.net)}</td>
    </tr>`;
}

function renderPay() {
  document.getElementById("payTable").innerHTML = `
    <thead><tr>
      <th>序号</th><th>收款人账户名</th><th>收款人开户行</th>
      <th>收款人账号</th><th>原币</th><th>收款金额</th>
    </tr></thead>
    <tbody>${PAGE.payments
      .map(
        (x) => `<tr>
        <td>${x.seq}</td><td>${x.name}</td><td class="left">${x.bank}</td>
        <td>${x.account}</td><td>${x.currency}</td><td class="num">${money(x.amount)}</td>
      </tr>`,
      )
      .join("")}</tbody>`;
}

function renderRecords() {
  const table = document.getElementById("recordTable");
  const show = document.getElementById("showRecords").checked;
  table.hidden = !show;
  if (!show) return;
  const scope = document.querySelector("input[name=scope]:checked").value;
  document.getElementById("scopeHint").textContent = `当前范围：${scope}`;
  const rows = PAGE.records;
  table.innerHTML = `
    <thead><tr>
      <th>时间</th><th>节点名称</th><th>操作者</th><th>操作</th><th>处理意见</th>
    </tr></thead>
    <tbody>${rows
      .map(
        (x) => `<tr>
        <td>${x.time}</td><td>${x.node}</td><td>${x.actor}</td>
        <td class="left">${x.action}</td><td class="left">${x.comment || ""}</td>
      </tr>`,
      )
      .join("")}</tbody>`;
}

function bindFlow() {
  const names = [
    ["处理", "流程处理"],
    ["状态", "流程状态"],
    ["图", "流程图"],
    ["表格", "流程表格"],
    ["日志", "流程日志"],
  ];
  const nav = document.getElementById("flowTabs");
  nav.innerHTML = names
    .map(([id, label], i) => `<button type="button" data-pane="${id}" class="${i === 0 ? "on" : ""}">${label}</button>`)
    .join("");
  nav.addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    nav.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn));
    document.querySelectorAll(".pane").forEach((p) => {
      p.classList.toggle("on", p.dataset.pane === btn.dataset.pane);
    });
  });
  document.getElementById("showRecords").addEventListener("change", renderRecords);
  document.querySelectorAll("input[name=scope]").forEach((el) => {
    el.addEventListener("change", renderRecords);
  });
  document.getElementById("flowTrack").addEventListener("click", (e) => {
    e.preventDefault();
    toast("已打开流程跟踪（演示）");
  });
  document.getElementById("flowFoot").textContent = PAGE.duration;
}

function mockAnalyze(b) {
  const total = Number(b.total || 0);
  const risks = [];
  if (String(b.remark || "") === "1111") risks.push("说明仅填写「1111」，摘要信息不完整。");
  if (total < 100) risks.push("整单金额较小，请核对是否漏报发票。");
  const suggestion = risks.length ? "review" : "pass";
  return {
    source: "mock",
    summary: `${b.applicant} 提交访客报销 ${money(total)} 元，费用归属 ${b.cost_center}，产品线以 APN-A 为主。`,
    risks,
    suggestion,
    suggestion_label: { pass: "建议通过", review: "建议复核", reject: "建议退回" }[suggestion],
    reason: "本页本地规则。接专家时由 OA 后台读 .env。",
  };
}

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderResult(r) {
  const mod = document.getElementById("aiMod");
  const body = document.getElementById("aiBody");
  mod.hidden = false;
  const risks = (r.risks || [])
    .map((x) => `<li>${esc(x)}</li>`)
    .join("");
  const sug = ["pass", "review", "reject"].includes(r.suggestion) ? r.suggestion : "review";
  body.innerHTML = `
    <table class="kv">
      <tr>
        <th>分析结论</th>
        <td><span class="badge ${sug}">${esc(r.suggestion_label || "建议复核")}</span></td>
      </tr>
      <tr>
        <th>摘要</th>
        <td>${esc(r.summary || "—")}</td>
      </tr>
      <tr>
        <th>风险提示</th>
        <td>${risks ? `<ul class="risks">${risks}</ul>` : "—"}</td>
      </tr>
      <tr>
        <th>判断理由</th>
        <td>${esc(r.reason || "—")}</td>
      </tr>
      <tr>
        <th>核验附件</th>
        <td>${(r.attachments || []).length ? esc((r.attachments || []).join("、")) : "本单无附件"}</td>
      </tr>
    </table>
    ${r.parse_ok === false ? '<p class="err">未解析到结构化字段，原始对话不在本页展示。</p>' : ""}`;
}

async function bindAi() {
  try {
    const res = await fetch("/api/status");
    if (res.ok) {
      const data = await res.json();
      document.getElementById("aiMode").textContent = data.octop_live ? "已接专家" : "未配账号（本页模拟）";
      const names = Array.isArray(data.attachments) ? data.attachments : [];
      PAGE.info.附件 = names.length ? names.join("、") : "暂无附件";
      renderInfo();
    }
  } catch (_) {
    document.getElementById("aiMode").textContent = "未配账号（本页模拟）";
    PAGE.info.附件 = "暂无附件";
    renderInfo();
  }
  document.getElementById("aiBtn").addEventListener("click", async () => {
    const btn = document.getElementById("aiBtn");
    const mod = document.getElementById("aiMod");
    const body = document.getElementById("aiBody");
    mod.hidden = false;
    btn.disabled = true;
    body.innerHTML = '<p class="spin">正在分析本单…</p>';
    const bill = billPayload();
    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scene: "visitor-bx", document: bill }),
      });
      if (res.ok) {
        renderResult(await res.json());
        return;
      }
      const data = await res.json().catch(() => ({}));
      if (res.status !== 404) {
        body.innerHTML = `<p class="err">${data.detail || res.statusText}</p>`;
        return;
      }
      renderResult(mockAnalyze(bill));
    } catch (_) {
      renderResult(mockAnalyze(bill));
    } finally {
      btn.disabled = false;
    }
  });
}

renderHead();
renderInfo();
renderExpenses();
renderPay();
bindFlow();
renderRecords();
bindAi();
