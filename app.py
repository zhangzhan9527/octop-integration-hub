"""Mock OA pages. Browser talks only to this app; Octop is server-side."""

from __future__ import annotations

import json
import os
import re
import ssl
from typing import Any
from urllib.parse import urlparse

import httpx
import websockets
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

ROOT = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(title="OA 演示")

SAMPLE_DOC = {
    "bill_no": "SMCBX2026100014",
    "title": "SMCBX2026100014_访客报销_谭林_2026-10-22",
    "applicant": "谭林",
    "company": "深圳市芯智云信息技术有限公司",
    "cost_center": "开发组",
    "currency": "人民币",
    "region": "深圳",
    "period": "2026-10",
    "remark": "1111",
    "related_doc": "SMC2026100002_ces_向岚超_2026-10-15",
    "total": 13.0,
    "lines": [
        {
            "date": "2026-10-22",
            "item": "交际费用-其他",
            "amount": 11.0,
            "approved": 11.0,
            "tax": 0.0,
            "net": 11.0,
            "product_line": "APN-A",
            "usage": "拜访绍兴中科通信设备有限公司",
            "report_no": "VK202610-0121",
            "cost_center": "开发组",
            "invoice": "无",
        },
        {
            "date": "2026-10-22",
            "item": "国内差旅费-住宿费",
            "amount": 1.0,
            "approved": 1.0,
            "tax": 0.0,
            "net": 1.0,
            "product_line": "APN-A",
            "usage": "",
            "report_no": "VK202610-0121",
            "cost_center": "开发组",
            "invoice": "无",
        },
        {
            "date": "2026-10-22",
            "item": "汽车费-停车费",
            "amount": 1.0,
            "approved": 1.0,
            "tax": 0.0,
            "net": 1.0,
            "product_line": "APN-A",
            "usage": "",
            "report_no": "VK202610-0121",
            "cost_center": "开发组",
            "invoice": "无",
        },
    ],
}


class AnalyzeBody(BaseModel):
    scene: str | None = None
    document: dict[str, Any] | None = None
    bill: dict[str, Any] | None = None


def _octop_cfg() -> dict[str, str]:
    return {
        "base": os.environ.get("OCTOP_BASE_URL", "").rstrip("/"),
        "user": os.environ.get("OCTOP_USERNAME", "").strip(),
        "password": os.environ.get("OCTOP_PASSWORD", ""),
        "agent_id": os.environ.get("OCTOP_AGENT_ID", "").strip(),
    }


def mock_analyze(bill: dict[str, Any]) -> dict[str, Any]:
    total = float(bill.get("total") or 0)
    entertain = 0.0
    for line in bill.get("lines") or []:
        if "招待" in str(line.get("item") or ""):
            entertain += float(line.get("amount") or 0)
    risks: list[str] = []
    if entertain > 3000:
        risks.append(f"招待费 {entertain:.2f} 元，超过部门单次限额 3000 元。")
    if total > 10000:
        risks.append("整单金额超过 1 万元，按制度需二级审批。")
    invoices = [str(x.get("invoice") or "") for x in (bill.get("lines") or [])]
    if any("部分" in x or "缺失" in x for x in invoices):
        risks.append("存在未齐套发票，建议财务复核后再付。")
    suggestion = "review" if risks else "pass"
    summary = (
        f"{bill.get('applicant')} 提交差旅报销 {total:.2f} 元，"
        f"含机票、住宿、招待与交通。招待占比偏高，"
        f"申请人说明为客户临时增员。"
    )
    return {
        "source": "mock",
        "summary": summary,
        "risks": risks or ["未发现明显合规问题（模拟规则）。"],
        "suggestion": suggestion,
        "suggestion_label": {"pass": "建议通过", "review": "建议复核", "reject": "建议退回"}[
            suggestion
        ],
        "reason": "本地规则模拟，未调用专家。配置 .env 后走 Octop。",
    }


def _extract_json(text: str) -> dict[str, Any] | None:
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    blob = fence.group(1) if fence else None
    if blob is None:
        m = re.search(r"\{[\s\S]*\}", text)
        blob = m.group(0) if m else None
    if not blob:
        return None
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def build_prompt(doc: dict[str, Any]) -> str:
    return (
        "你是企业内部单据审核助手。根据下面的单据 JSON，给出分析。"
        "只输出一个 JSON 对象，不要 Markdown 说明，字段必须是：\n"
        '{"summary":"一段中文摘要","risks":["风险1","风险2"],'
        '"suggestion":"pass 或 review 或 reject","reason":"判断理由"}\n'
        "suggestion：无明显问题用 pass；需人工看用 review；明显违规用 reject。\n"
        f"单据：\n{json.dumps(doc, ensure_ascii=False, indent=2)}"
    )


def _http() -> httpx.AsyncClient:
    # Windows 系统代理（本机 7897）会劫持内网 HTTPS，TLS 失败变成 500。
    return httpx.AsyncClient(verify=False, timeout=30.0, trust_env=False)


async def octop_login(base: str, username: str, password: str) -> str:
    async with _http() as client:
        r = await client.post(
            f"{base}/api/auth/login",
            json={"username": username, "password": password},
        )
        if r.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"Octop 登录失败 HTTP {r.status_code}: {r.text[:400]}",
            )
        token = r.json().get("access_token")
        if not token:
            raise HTTPException(status_code=502, detail="Octop 登录未返回 access_token")
        return str(token)


async def octop_new_thread(base: str, token: str, agent_id: str) -> str:
    async with _http() as client:
        r = await client.post(
            f"{base}/api/agents/{agent_id}/threads",
            headers={"Authorization": f"Bearer {token}"},
            params={"rebind": "false"},
            json={},
        )
        if r.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"创建会话失败 HTTP {r.status_code}: {r.text[:400]}",
            )
        tid = r.json().get("thread_id")
        if not tid:
            raise HTTPException(status_code=502, detail="创建会话未返回 thread_id")
        return str(tid)


async def octop_turn(base: str, token: str, agent_id: str, thread_id: str, text: str) -> str:
    parsed = urlparse(base)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    ws_url = f"{scheme}://{parsed.netloc}/api/agents/{agent_id}/chat/ws?token={token}"
    ssl_ctx = ssl._create_unverified_context() if scheme == "wss" else None
    chunks: list[str] = []
    err: str | None = None
    async with websockets.connect(
        ws_url,
        ssl=ssl_ctx,
        max_size=8 * 1024 * 1024,
        open_timeout=20,
        close_timeout=10,
    ) as ws:
        await ws.send(
            json.dumps(
                {
                    "type": "user_turn",
                    "text": text,
                    "thread_id": thread_id,
                    "hitl_policy": {"mode": "allow_all"},
                },
                ensure_ascii=False,
            )
        )
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            kind = str(msg.get("type") or "")
            if kind == "token":
                chunks.append(str(msg.get("content") or ""))
            elif kind in {"assistant", "text", "message"}:
                chunks.append(str(msg.get("content") or msg.get("text") or ""))
            elif kind == "error":
                err = str(msg.get("message") or raw)
                break
            elif kind == "done":
                break
    if err:
        raise HTTPException(status_code=502, detail=f"专家运行失败: {err[:500]}")
    return "".join(chunks).strip()


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(os.path.join(ROOT, "index.html"))


@app.get("/api/status")
async def api_status() -> dict[str, Any]:
    cfg = _octop_cfg()
    live = bool(cfg["base"] and cfg["user"] and cfg["agent_id"])
    return {
        "octop_live": live,
        "octop_base": cfg["base"] or None,
        "agent_id": cfg["agent_id"] or None,
    }


@app.post("/api/analyze")
async def api_analyze(body: AnalyzeBody) -> dict[str, Any]:
    bill = body.document or body.bill or SAMPLE_DOC
    cfg = _octop_cfg()
    if not (cfg["base"] and cfg["user"] and cfg["agent_id"]):
        return mock_analyze(bill)
    if not cfg["password"]:
        raise HTTPException(
            status_code=400,
            detail="已配置 Octop 地址但缺少 OCTOP_PASSWORD。本机账号请用 /login?local=1 的密码，或先走模拟（清空 OCTOP_BASE_URL）。",
        )
    try:
        token = await octop_login(cfg["base"], cfg["user"], cfg["password"])
        thread_id = await octop_new_thread(cfg["base"], token, cfg["agent_id"])
        raw = await octop_turn(
            cfg["base"], token, cfg["agent_id"], thread_id, build_prompt(bill)
        )
    except HTTPException:
        raise
    except (httpx.HTTPError, OSError, websockets.exceptions.WebSocketException) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"连不上 Octop {cfg['base']}: {exc}",
        ) from exc
    parsed = _extract_json(raw) or {}
    suggestion = str(parsed.get("suggestion") or "review").lower()
    if suggestion not in {"pass", "review", "reject"}:
        suggestion = "review"
    labels = {"pass": "建议通过", "review": "建议复核", "reject": "建议退回"}
    risks = parsed.get("risks")
    if not isinstance(risks, list):
        risks = [str(risks)] if risks else []
    risks = [str(x) for x in risks if str(x).strip()]
    return {
        "source": "octop",
        "thread_id": thread_id,
        "agent_id": cfg["agent_id"],
        "summary": str(parsed.get("summary") or raw[:800] or "专家未返回摘要"),
        "risks": risks or ["专家未列出风险条目。"],
        "suggestion": suggestion,
        "suggestion_label": labels[suggestion],
        "reason": str(parsed.get("reason") or ""),
        "raw_preview": raw[:1200],
    }


app.mount(
    "/scenes",
    StaticFiles(directory=os.path.join(ROOT, "scenes"), html=True),
    name="scenes",
)
