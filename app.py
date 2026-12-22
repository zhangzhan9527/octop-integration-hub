"""Mock OA pages. Browser talks only to this app; Octop is server-side."""

from __future__ import annotations

import json
import os
import re
import ssl
from pathlib import Path
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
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
        "attachments_dir": os.environ.get("OCTOP_ATTACHMENTS_DIR", "").strip(),
    }


_ATTACH_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif"}


def local_attachment_paths() -> list[Path]:
    raw = os.environ.get("OCTOP_ATTACHMENTS_DIR", "").strip()
    if not raw:
        return []
    folder = Path(raw)
    if not folder.is_dir():
        return []
    return sorted(
        p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in _ATTACH_EXTS
    )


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
        "parse_ok": True,
        "summary": summary,
        "risks": risks or ["未发现明显合规问题（模拟规则）。"],
        "suggestion": suggestion,
        "suggestion_label": {"pass": "建议通过", "review": "建议复核", "reject": "建议退回"}[
            suggestion
        ],
        "reason": "本地规则模拟，未调用专家。配置 .env 后走 Octop。",
        "attachments": list(bill.get("attachments") or []),
    }


def _extract_json(text: str) -> dict[str, Any] | None:
    if not text or not text.strip():
        return None
    stripped = text.strip()
    try:
        data = json.loads(stripped)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidates: list[str] = []
    if fence:
        candidates.append(fence.group(1))
    start = text.find("{")
    if start >= 0:
        decoder = json.JSONDecoder()
        try:
            data, _end = decoder.raw_decode(text[start:])
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
        candidates.append(text[start : text.rfind("}") + 1])
    for blob in candidates:
        try:
            data = json.loads(blob)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return None


def _structured_result(
    *,
    source: str,
    thread_id: str | None,
    agent_id: str | None,
    parsed: dict[str, Any] | None,
) -> dict[str, Any]:
    labels = {"pass": "建议通过", "review": "建议复核", "reject": "建议退回"}
    if not parsed:
        return {
            "source": source,
            "parse_ok": False,
            "thread_id": thread_id,
            "agent_id": agent_id,
            "summary": "",
            "risks": [],
            "suggestion": "review",
            "suggestion_label": labels["review"],
            "reason": "专家未返回可解析的结构化结果，页面不展示原始对话。",
        }
    suggestion = str(parsed.get("suggestion") or "review").lower()
    if suggestion not in labels:
        suggestion = "review"
    risks = parsed.get("risks")
    if not isinstance(risks, list):
        risks = [str(risks)] if risks else []
    risks = [str(x) for x in risks if str(x).strip()]
    return {
        "source": source,
        "parse_ok": True,
        "thread_id": thread_id,
        "agent_id": agent_id,
        "summary": str(parsed.get("summary") or "").strip(),
        "risks": risks,
        "suggestion": suggestion,
        "suggestion_label": labels[suggestion],
        "reason": str(parsed.get("reason") or "").strip(),
    }


def build_prompt(doc: dict[str, Any], attachment_names: list[str]) -> str:
    extra = ""
    if attachment_names:
        extra = (
            "本单另有附件："
            + "、".join(attachment_names)
            + "。请阅读附件（发票 PDF/图片），核对金额、日期、销方/购方是否与单据一致；"
            "不一致必须写入 risks。\n"
        )
    return (
        "你是企业内部单据审核助手。根据下面的单据 JSON"
        + ("和附件" if attachment_names else "")
        + "给出分析。"
        "只输出一个 JSON 对象，不要 Markdown 说明，字段必须是：\n"
        '{"summary":"一段中文摘要","risks":["风险1","风险2"],'
        '"suggestion":"pass 或 review 或 reject","reason":"判断理由"}\n'
        "suggestion：无明显问题用 pass；需人工看用 review；明显违规用 reject。\n"
        + extra
        + f"单据：\n{json.dumps(doc, ensure_ascii=False, indent=2)}"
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


async def octop_upload(
    base: str, token: str, agent_id: str, path: Path
) -> dict[str, str]:
    suffix = path.suffix.lower()
    mime = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(suffix, "application/octet-stream")
    data = path.read_bytes()
    async with _http() as client:
        r = await client.post(
            f"{base}/api/agents/{agent_id}/upload",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": (path.name, data, mime)},
            timeout=60.0,
        )
    if r.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"上传附件失败 HTTP {r.status_code}: {r.text[:400]}",
        )
    body = r.json()
    workspace_path = str(body.get("workspace_path") or body.get("path") or "")
    if not workspace_path:
        raise HTTPException(status_code=502, detail="上传附件未返回 workspace_path")
    return {
        "filename": str(body.get("filename") or path.name),
        "media_type": str(body.get("media_type") or mime),
        "workspace_path": workspace_path,
        "url": str(body.get("url") or ""),
    }


def _user_turn_payload(
    thread_id: str,
    text: str,
    files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for item in files or []:
        mime = item.get("media_type") or ""
        if mime.startswith("image/"):
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "url",
                        "url": item.get("url") or "",
                        "media_type": mime,
                    },
                    "preview_url": item.get("url") or "",
                    "workspace_path": item["workspace_path"],
                    "filename": item.get("filename") or "attachment",
                }
            )
        else:
            content.append(
                {
                    "type": "file",
                    "filename": item.get("filename") or "attachment",
                    "media_type": mime,
                    "workspace_path": item["workspace_path"],
                }
            )
    return {
        "type": "user_turn",
        "text": text,
        "thread_id": thread_id,
        "hitl_policy": {"mode": "allow_all"},
        "messages": [{"role": "user", "content": content if files else text}],
    }


_REPORT_EXTS = {".html", ".htm", ".md"}


@dataclass
class TurnOutcome:
    text: str
    files: list[dict[str, str]] = field(default_factory=list)


def _ws_text_piece(msg: dict[str, Any]) -> str:
    content = msg.get("content") if "content" in msg else msg.get("text")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            kind = str(block.get("type") or "text")
            if kind in {"text", "token", ""}:
                piece = block.get("text") or block.get("content")
                if isinstance(piece, str) and piece:
                    parts.append(piece)
        return "".join(parts)
    return ""


def _collect_file_refs(obj: Any, acc: list[dict[str, str]]) -> None:
    if isinstance(obj, dict):
        name = str(obj.get("name") or obj.get("tool") or "")
        kind = str(obj.get("type") or "")
        raw_path = obj.get("workspace_path") or obj.get("path") or obj.get("file_path")
        if isinstance(raw_path, str) and raw_path.strip():
            path = raw_path.strip().replace("\\", "/")
            leaf = path.rsplit("/", 1)[-1]
            ext = Path(leaf).suffix.lower()
            inbound = "/inbound/" in f"/{path.lower()}/" or path.lower().startswith(
                "inbound/"
            )
            if not inbound and (
                ext in _REPORT_EXTS or kind == "file" or "send_file" in name.lower()
            ):
                if ext in _REPORT_EXTS or kind == "file":
                    acc.append(
                        {
                            "workspace_path": path,
                            "filename": str(obj.get("filename") or leaf),
                            "media_type": str(obj.get("media_type") or ""),
                        }
                    )
        for value in obj.values():
            _collect_file_refs(value, acc)
    elif isinstance(obj, list):
        for item in obj:
            _collect_file_refs(item, acc)


def _dedupe_files(items: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in items:
        key = item.get("workspace_path") or ""
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


async def iter_octop_turn(
    base: str,
    token: str,
    agent_id: str,
    thread_id: str,
    text: str,
    files: list[dict[str, str]] | None = None,
) -> AsyncIterator[str]:
    outcome = await run_octop_turn(base, token, agent_id, thread_id, text, files)
    if outcome.text:
        yield outcome.text


async def run_octop_turn(
    base: str,
    token: str,
    agent_id: str,
    thread_id: str,
    text: str,
    files: list[dict[str, str]] | None = None,
) -> TurnOutcome:
    parsed = urlparse(base)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    ws_url = f"{scheme}://{parsed.netloc}/api/agents/{agent_id}/chat/ws?token={token}"
    ssl_ctx = ssl._create_unverified_context() if scheme == "wss" else None
    payload = _user_turn_payload(thread_id, text, files)
    err: str | None = None
    chunks: list[str] = []
    found: list[dict[str, str]] = []
    async with websockets.connect(
        ws_url,
        ssl=ssl_ctx,
        max_size=8 * 1024 * 1024,
        open_timeout=20,
        close_timeout=10,
        ping_interval=20,
        ping_timeout=60,
    ) as ws:
        await ws.send(json.dumps(payload, ensure_ascii=False))
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            _collect_file_refs(msg, found)
            kind = str(msg.get("type") or "")
            if kind == "token":
                piece = str(msg.get("content") or "")
                if piece:
                    chunks.append(piece)
            elif kind in {"assistant", "text", "message"}:
                piece = _ws_text_piece(msg)
                if piece:
                    chunks.append(piece)
            elif kind == "error":
                err = str(msg.get("message") or raw)
                break
            elif kind == "done":
                break
    if err:
        raise HTTPException(status_code=502, detail=f"专家运行失败: {err[:500]}")
    return TurnOutcome(text="".join(chunks).strip(), files=_dedupe_files(found))


async def octop_download(
    base: str, token: str, agent_id: str, workspace_path: str
) -> bytes:
    async with _http() as client:
        r = await client.get(
            f"{base}/api/agents/{agent_id}/workspace/download",
            headers={"Authorization": f"Bearer {token}"},
            params={"path": workspace_path},
            timeout=60.0,
        )
    if r.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"下载专家文件失败 HTTP {r.status_code}: {r.text[:400]}",
        )
    return r.content


async def octop_turn(
    base: str,
    token: str,
    agent_id: str,
    thread_id: str,
    text: str,
    files: list[dict[str, str]] | None = None,
) -> str:
    return (await run_octop_turn(base, token, agent_id, thread_id, text, files)).text


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(os.path.join(ROOT, "index.html"))


@app.get("/api/status")
async def api_status() -> dict[str, Any]:
    cfg = _octop_cfg()
    live = bool(cfg["base"] and cfg["user"] and cfg["agent_id"])
    chat_agent = os.environ.get("OCTOP_CHAT_AGENT_ID", "").strip() or cfg["agent_id"] or None
    names = [p.name for p in local_attachment_paths()]
    return {
        "octop_live": live,
        "octop_base": cfg["base"] or None,
        "agent_id": cfg["agent_id"] or None,
        "chat_agent_id": chat_agent,
        "form_agent_id": os.environ.get("OCTOP_FORM_AGENT_ID", "").strip()
        or cfg["agent_id"]
        or None,
        "attachments": names,
        "attachments_dir": cfg["attachments_dir"] or None,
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
        paths = local_attachment_paths()
        uploaded: list[dict[str, str]] = []
        for path in paths:
            uploaded.append(
                await octop_upload(cfg["base"], token, cfg["agent_id"], path)
            )
        names = [p.name for p in paths]
        if names:
            bill = dict(bill)
            bill["attachments"] = names
        raw = await octop_turn(
            cfg["base"],
            token,
            cfg["agent_id"],
            thread_id,
            build_prompt(bill, names),
            files=uploaded,
        )
    except HTTPException:
        raise
    except (httpx.HTTPError, OSError, websockets.exceptions.WebSocketException) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"连不上 Octop {cfg['base']}: {exc}",
        ) from exc
    result = _structured_result(
        source="octop",
        thread_id=thread_id,
        agent_id=cfg["agent_id"],
        parsed=_extract_json(raw),
    )
    result["attachments"] = names
    return result


from scene1_customer import router as scene1_customer_router
from scene2_chat import router as scene2_router
from scene3_form import router as scene3_router

app.include_router(scene1_customer_router)
app.include_router(scene2_router)
app.include_router(scene3_router)

app.mount(
    "/scenes",
    StaticFiles(directory=os.path.join(ROOT, "scenes"), html=True),
    name="scenes",
)
