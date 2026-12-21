const DEMO_USER = new URLSearchParams(location.search).get("user") || "liwei";

let draftId = null;
let schema = null;
let lastStatus = null;

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    el.hidden = true;
  }, 2200);
}

function headers() {
  return { "Content-Type": "application/json", "X-Demo-User": DEMO_USER };
}

function toLocal(oaDt) {
  if (!oaDt) return "";
  return String(oaDt).trim().replace(" ", "T").slice(0, 16);
}

function fromLocal(localDt) {
  if (!localDt) return "";
  return String(localDt).replace("T", " ").slice(0, 16);
}

function fillForm(fields) {
  if (!fields) return;
  if (fields.leave_type) document.getElementById("leave_type").value = fields.leave_type;
  if (fields.start_at) document.getElementById("start_at").value = toLocal(fields.start_at);
  if (fields.end_at) document.getElementById("end_at").value = toLocal(fields.end_at);
  if (fields.reason) document.getElementById("reason").value = fields.reason;
  setDuration(fields.duration_days);
}

function readForm() {
  return {
    leave_type: document.getElementById("leave_type").value,
    start_at: fromLocal(document.getElementById("start_at").value),
    end_at: fromLocal(document.getElementById("end_at").value),
    reason: document.getElementById("reason").value.trim(),
  };
}

function setDuration(days) {
  const el = document.getElementById("durationCell");
  el.textContent = days == null || days === "" ? "—" : `${days} 天`;
}

function setStamp(text, kind) {
  const el = document.getElementById("formStamp");
  el.textContent = text;
  el.className = "stamp" + (kind ? " " + kind : "");
}

function setSubmitEnabled(on) {
  document.getElementById("submitBtn").disabled = !on;
}

function renderStatus(r) {
  lastStatus = r.status;
  const box = document.getElementById("aiStatus");
  const qs = (r.clarification_questions || []).map((x) => `<li>${esc(x)}</li>`).join("");
  const ves = (r.validation_errors || [])
    .map((x) => `<li>${esc(x.message || x)}</li>`)
    .join("");
  const notes = (r.notes || []).map((x) => `<li>${esc(x)}</li>`).join("");
  let head = "";
  if (r.status === "ready_for_review") {
    head = '<p class="ok">已识别字段并通过 OA 模拟校验，请检查表单后确认提交。</p>';
    setStamp("待确认", "ok");
    setSubmitEnabled(true);
  } else if (r.status === "needs_clarification") {
    head = '<p class="warn">信息不足，请补充后再识别。已识别字段会填入表单，但不允许提交。</p>';
    setStamp("待补充");
    setSubmitEnabled(false);
  } else if (r.status === "validation_failed") {
    head = '<p class="err">OA 业务规则未通过，不能按当前结果提交。</p>';
    setStamp("校验失败", "bad");
    setSubmitEnabled(false);
  } else {
    head = '<p class="err">识别失败。</p>';
    setStamp("失败", "bad");
    setSubmitEnabled(false);
  }
  box.innerHTML =
    head +
    (qs ? `<p>澄清问题</p><ul>${qs}</ul>` : "") +
    (ves ? `<p>校验提示</p><ul class="err">${ves}</ul>` : "") +
    (notes ? `<p>说明</p><ul>${notes}</ul>` : "") +
    (r.source ? `<p class="hint">来源：${r.source === "octop" ? "已接专家 oa-hr" : "本页模拟"}</p>` : "");
}

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

async function loadSchema() {
  const res = await fetch("/api/ai/form-drafts/schema", { headers: { "X-Demo-User": DEMO_USER } });
  if (!res.ok) throw new Error("无法加载表单定义");
  schema = await res.json();
  fillSelect("leave_type", "leave_type");
  document.getElementById("applicant").textContent = DEMO_USER;
  document.getElementById("balance").textContent = `${schema.annual_balance_days} 天`;
  document.getElementById("todayCell").textContent = schema.current_date;
  document.getElementById("aiMode").textContent = schema.octop_live
    ? `已接专家 ${schema.form_agent_id || ""}`
    : "未配账号（本页模拟）";
  document.getElementById("metaLine").textContent =
    `时区 ${schema.timezone} · Schema ${schema.schema.schema_version}`;
  document.getElementById("demoNote").textContent =
    `场景 3 Demo：员工 ${DEMO_USER}。时间精确到分钟，如 2026-12-22 09:00。上午 09:00-12:30 计 0.5 天，下午半天 14:15-18:15。可用 ?user=zhangsan 测年假余额为 0。`;
}

function fillSelect(selectId, fieldName) {
  const sel = document.getElementById(selectId);
  const opts = (((schema.schema || {}).fields || []).find((f) => f.name === fieldName) || {})
    .options || [];
  for (const o of opts) {
    const el = document.createElement("option");
    el.value = o.value;
    el.textContent = o.label;
    sel.appendChild(el);
  }
}

async function interpret() {
  const text = document.getElementById("nlInput").value.trim();
  if (!text) {
    toast("请先输入请假描述");
    return;
  }
  const btn = document.getElementById("interpretBtn");
  btn.disabled = true;
  document.getElementById("aiStatus").innerHTML = "<p>正在识别…</p>";
  try {
    const res = await fetch("/api/ai/form-drafts/interpret", {
      method: "POST",
      headers: headers(),
      body: JSON.stringify({
        form_type: "leave_request",
        schema_version: "1.0",
        input_text: text,
        draft_id: draftId,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    draftId = data.draft_id;
    fillForm(data.fields);
    renderStatus(data);
  } catch (err) {
    document.getElementById("aiStatus").innerHTML = `<p class="err">${esc(err.message || err)}</p>`;
  } finally {
    btn.disabled = false;
  }
}

async function submit(e) {
  e.preventDefault();
  if (!draftId) {
    toast("请先使用 AI 快速录单生成草稿（便于幂等与会话隔离）");
    return;
  }
  const btn = document.getElementById("submitBtn");
  btn.disabled = true;
  try {
    const res = await fetch("/api/ai/form-drafts/submit", {
      method: "POST",
      headers: headers(),
      body: JSON.stringify({ draft_id: draftId, fields: readForm() }),
    });
    const data = await res.json();
    if (!res.ok) {
      const d = data.detail;
      const msg = Array.isArray(d) ? d.map((x) => x.message).join("；") : d || res.statusText;
      throw new Error(msg);
    }
    setStamp("已提交(模拟)", "ok");
    document.getElementById("aiStatus").innerHTML =
      `<p class="ok">${esc(data.message)} 单号 ${esc(data.record_id)}${
        data.idempotent ? "（重复提交已忽略）" : ""
      }</p>`;
    toast("模拟提交成功");
  } catch (err) {
    toast(String(err.message || err));
    btn.disabled = false;
  }
}

function boot() {
  document.getElementById("aiBtn").addEventListener("click", () => {
    document.getElementById("aiPanel").hidden = false;
    document.getElementById("nlInput").focus();
  });
  document.getElementById("interpretBtn").addEventListener("click", interpret);
  document.getElementById("leaveForm").addEventListener("submit", submit);
  loadSchema().catch((err) => toast(String(err.message || err)));
}

boot();
