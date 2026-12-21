const DEMO_USER = new URLSearchParams(location.search).get("user") || "liwei";
const CONTRACT_ID = new URLSearchParams(location.search).get("id") || "HT-2026-0088";

let conversationId = null;
let streaming = false;

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    el.hidden = true;
  }, 2000);
}

function money(n) {
  return Number(n).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function apiHeaders() {
  return { "Content-Type": "application/json", "X-Demo-User": DEMO_USER };
}

async function loadContract() {
  const res = await fetch(`/api/demo/contracts/${encodeURIComponent(CONTRACT_ID)}`, {
    headers: { "X-Demo-User": DEMO_USER },
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || res.statusText);
  }
  return res.json();
}

function renderContract(c) {
  document.getElementById("docTitle").textContent = `${c.contract_id}_${c.title}`;
  document.getElementById("contractId").textContent = c.contract_id;
  document.getElementById("statusStamp").textContent = c.status;
  const rows = [
    ["合同编号", c.contract_id, "合同名称", c.title],
    ["供应商", c.vendor, "采购方", c.buyer],
    ["合同金额（元）", money(c.amount_cny), "签订日期", c.sign_date],
    ["当前状态", c.status, "当前员工", DEMO_USER],
  ];
  document.getElementById("infoTable").innerHTML = rows
    .map(
      ([k1, v1, k2, v2]) =>
        `<tr><th>${k1}</th><td>${esc(v1)}</td><th>${k2}</th><td>${esc(v2)}</td></tr>`,
    )
    .join("");
  document.getElementById("recordTable").innerHTML = `
    <thead><tr><th>时间</th><th>节点</th><th>操作者</th><th>操作</th></tr></thead>
    <tbody>
      <tr><td>2026-04-10 09:20</td><td>法务初审</td><td>陈敏</td><td>通过</td></tr>
      <tr><td>2026-04-11 14:05</td><td>部门负责人</td><td>王强</td><td>提交审批</td></tr>
      <tr><td>2026-04-12 10:00</td><td>财务审核</td><td>${esc(DEMO_USER)}</td><td>处理中</td></tr>
    </tbody>`;
  document.getElementById("demoNote").textContent =
    `场景 2 Demo：员工 ${DEMO_USER} 在本页打开自建聊天窗口，多轮问题走同一 Octop Thread。` +
    ` 可换用户 ?user=wangwu&id=HT-2026-0099 验证权限隔离。`;
}

function renderToolbar() {
  document.getElementById("toolbar").innerHTML = `
    <button type="button" data-act="print">打印合同</button>
    <button type="button" data-act="flow">查看流程</button>
    <button type="button" class="primary" id="openChat">合同审批助手</button>`;
  document.querySelectorAll("[data-act]").forEach((btn) => {
    btn.addEventListener("click", () => toast(`已模拟：${btn.dataset.act}`));
  });
  document.getElementById("openChat").addEventListener("click", openChat);
}

function appendMessage(role, content, streamingPartial) {
  const log = document.getElementById("chatLog");
  const last = log.querySelector(`[data-role="${role}"][data-streaming="1"]`);
  if (streamingPartial && last) {
    last.querySelector(".bubble").textContent = content;
    log.scrollTop = log.scrollHeight;
    return last;
  }
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.dataset.role = role;
  if (streamingPartial) div.dataset.streaming = "1";
  div.innerHTML = `<div class="bubble">${esc(content)}</div>`;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
  return div;
}

function renderMessages(messages) {
  const log = document.getElementById("chatLog");
  log.innerHTML = "";
  for (const m of messages || []) {
    const role = m.role === "user" ? "user" : m.role === "system" ? "system" : "assistant";
    if (role === "system") {
      appendMessage("system", m.content);
    } else {
      appendMessage(role, m.content);
    }
  }
}

async function openChat() {
  const dock = document.getElementById("chatDock");
  dock.hidden = false;
  if (conversationId) return;
  document.getElementById("chatMode").textContent = "连接中…";
  try {
    const res = await fetch("/api/chat/sessions", {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({ business_type: "contract", business_id: CONTRACT_ID }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    conversationId = data.conversation_id;
    document.getElementById("chatMode").textContent =
      data.source === "octop" ? "已接专家 · 多轮 Thread" : "本页模拟";
    renderMessages(data.messages);
  } catch (err) {
    document.getElementById("chatMode").textContent = "失败";
    toast(String(err.message || err));
  }
}

async function sendMessage(text) {
  if (!conversationId || streaming) return;
  const input = document.getElementById("chatInput");
  const sendBtn = document.getElementById("chatSend");
  streaming = true;
  sendBtn.disabled = true;
  appendMessage("user", text);
  input.value = "";

  const useStream = true;
  const assistantNode = appendMessage("assistant", "思考中…", true);

  try {
    const res = await fetch(
      `/api/chat/sessions/${encodeURIComponent(conversationId)}/messages/stream`,
      {
        method: "POST",
        headers: apiHeaders(),
        body: JSON.stringify({ text }),
      },
    );
    if (!res.ok || !useStream || !res.body) {
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || res.statusText);
      assistantNode.dataset.streaming = "0";
      assistantNode.querySelector(".bubble").textContent = data.reply || "";
      document.getElementById("chatMode").textContent =
        data.source === "octop" ? "已接专家 · 多轮 Thread" : "本页模拟";
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    let reply = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const parts = buf.split("\n\n");
      buf = parts.pop() || "";
      for (const block of parts) {
        const line = block.split("\n").find((l) => l.startsWith("data: "));
        if (!line) continue;
        const payload = JSON.parse(line.slice(6));
        if (payload.type === "token") {
          reply += payload.content || "";
          assistantNode.querySelector(".bubble").textContent = reply;
          document.getElementById("chatLog").scrollTop = document.getElementById("chatLog").scrollHeight;
        } else if (payload.type === "error") {
          throw new Error(payload.message || "流式错误");
        } else if (payload.type === "done") {
          reply = payload.reply || reply;
          assistantNode.dataset.streaming = "0";
          assistantNode.querySelector(".bubble").textContent = reply;
          document.getElementById("chatMode").textContent =
            payload.source === "octop" ? "已接专家 · 多轮 Thread" : "本页模拟";
        }
      }
    }
  } catch (err) {
    assistantNode.dataset.streaming = "0";
    assistantNode.querySelector(".bubble").textContent = `错误：${err.message || err}`;
  } finally {
    streaming = false;
    sendBtn.disabled = false;
    input.focus();
  }
}

function bindChat() {
  document.getElementById("chatClose").addEventListener("click", () => {
    document.getElementById("chatDock").hidden = true;
  });
  document.getElementById("chatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = document.getElementById("chatInput").value.trim();
    if (!text) return;
    if (!conversationId) {
      openChat().then(() => sendMessage(text));
      return;
    }
    sendMessage(text);
  });
}

async function loadChatAgentLabel() {
  try {
    const res = await fetch("/api/status");
    if (!res.ok) return;
    const data = await res.json();
    const id = data.chat_agent_id || data.agent_id;
    if (id) {
      document.getElementById("chatTitle").textContent =
        id === "oa-riskLegal" ? "法务风险助手" : `助手 · ${id}`;
      const mode = document.getElementById("chatMode");
      if (mode && !mode.textContent) mode.textContent = `专家 ${id}`;
    }
  } catch (_) {
    /* ignore */
  }
}

async function boot() {
  renderToolbar();
  bindChat();
  loadChatAgentLabel();
  try {
    const c = await loadContract();
    renderContract(c);
  } catch (err) {
    document.getElementById("docTitle").textContent = "无权或合同不存在";
    toast(String(err.message || err));
  }
}

boot();