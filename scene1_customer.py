"""Scene 1 extra: customer analysis that returns a viewable HTML report."""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import websockets
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app import (
    ROOT,
    _extract_json,
    _octop_cfg,
    octop_download,
    octop_login,
    octop_new_thread,
    run_octop_turn,
)

router = APIRouter()

ART_ROOT = Path(ROOT) / "data" / "artifacts"
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_HTML_FENCE = re.compile(r"```html\s*(.*?)```", re.S | re.I)

CUSTOMERS: list[dict[str, Any]] = [
    {
        "customer_id": "C-2024-0088",
        "name": "绍兴中科通信设备有限公司",
        "owner": "谭林",
        "region": "华东",
        "level": "A",
        "status": "合作中",
        "industry": "通信设备",
        "annual_target": 4_800_000,
        "ytd": 3_120_000,
        "last_visit": "2026-10-22",
        "months": [
            {"month": "2026-07", "amount": 420000},
            {"month": "2026-08", "amount": 510000},
            {"month": "2026-09", "amount": 380000},
            {"month": "2026-10", "amount": 640000},
            {"month": "2026-11", "amount": 590000},
            {"month": "2026-12", "amount": 580000},
        ],
        "orders": [
            {"no": "SO-261022-01", "date": "2026-10-22", "amount": 186000, "status": "已回款"},
            {"no": "SO-261118-04", "date": "2026-11-18", "amount": 274000, "status": "部分回款"},
            {"no": "SO-261205-02", "date": "2026-12-05", "amount": 152000, "status": "待发货"},
        ],
        "notes": "近期拜访频次高，10 月有一笔临时增员相关费用。回款周期较上半年拉长。",
    },
    {
        "customer_id": "C-2025-0012",
        "name": "深圳芯智云信息技术有限公司",
        "owner": "李薇",
        "region": "华南",
        "level": "B",
        "status": "合作中",
        "industry": "软件与信息服务",
        "annual_target": 2_400_000,
        "ytd": 960000,
        "last_visit": "2026-11-03",
        "months": [
            {"month": "2026-07", "amount": 210000},
            {"month": "2026-08", "amount": 180000},
            {"month": "2026-09", "amount": 90000},
            {"month": "2026-10", "amount": 160000},
            {"month": "2026-11", "amount": 140000},
            {"month": "2026-12", "amount": 180000},
        ],
        "orders": [
            {"no": "SO-260903-08", "date": "2026-09-03", "amount": 90000, "status": "已回款"},
            {"no": "SO-261103-11", "date": "2026-11-03", "amount": 140000, "status": "逾期 12 天"},
        ],
        "notes": "目标完成率偏低，存在一笔逾期回款。",
    },
    {
        "customer_id": "C-2023-0441",
        "name": "杭州云澜电子有限公司",
        "owner": "张三",
        "region": "华东",
        "level": "A",
        "status": "观察",
        "industry": "电子元器件",
        "annual_target": 6_000_000,
        "ytd": 5_410_000,
        "last_visit": "2026-12-01",
        "months": [
            {"month": "2026-07", "amount": 880000},
            {"month": "2026-08", "amount": 920000},
            {"month": "2026-09", "amount": 1010000},
            {"month": "2026-10", "amount": 860000},
            {"month": "2026-11", "amount": 790000},
            {"month": "2026-12", "amount": 950000},
        ],
        "orders": [
            {"no": "SO-260901-22", "date": "2026-09-01", "amount": 620000, "status": "已回款"},
            {"no": "SO-261201-03", "date": "2026-12-01", "amount": 410000, "status": "生产中"},
        ],
        "notes": "量在目标附近，近两月波动，需关注价格竞争。",
    },
]


class AnalyzeCustomerBody(BaseModel):
    customer_id: str | None = None


def _customer(customer_id: str) -> dict[str, Any]:
    for row in CUSTOMERS:
        if row["customer_id"] == customer_id:
            return row
    raise HTTPException(status_code=404, detail=f"客户不存在: {customer_id}")


def _safe_filename(name: str, fallback: str = "report.html") -> str:
    leaf = Path(str(name or "").replace("\\", "/")).name.strip() or fallback
    cleaned = _SAFE_NAME.sub("_", leaf).strip("._") or fallback
    if "." not in cleaned:
        cleaned = f"{cleaned}.html"
    return cleaned[:80]


def _artifact_dir(artifact_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{8,32}", artifact_id):
        raise HTTPException(status_code=404, detail="报告不存在")
    folder = ART_ROOT / artifact_id
    if not folder.is_dir():
        raise HTTPException(status_code=404, detail="报告不存在")
    return folder


def _write_artifact(filename: str, data: bytes, title: str) -> dict[str, str]:
    ART_ROOT.mkdir(parents=True, exist_ok=True)
    artifact_id = secrets.token_hex(8)
    folder = ART_ROOT / artifact_id
    folder.mkdir(parents=True, exist_ok=True)
    safe = _safe_filename(filename)
    (folder / safe).write_bytes(data)
    meta = {
        "artifact_id": artifact_id,
        "filename": safe,
        "title": title,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "size": len(data),
    }
    (folder / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "artifact_id": artifact_id,
        "title": title,
        "filename": safe,
        "view_url": f"/api/artifacts/{artifact_id}/{quote(safe)}",
        "mime": "text/html" if safe.lower().endswith((".html", ".htm")) else "text/markdown",
    }


def _svg_polyline(months: list[dict[str, Any]]) -> str:
    amounts = [float(x.get("amount") or 0) for x in months]
    if not amounts:
        return ""
    lo, hi = min(amounts), max(amounts)
    span = (hi - lo) or 1.0
    w, h, pad = 560, 180, 28
    pts: list[str] = []
    n = max(len(amounts) - 1, 1)
    for i, value in enumerate(amounts):
        x = pad + (w - 2 * pad) * i / n
        y = h - pad - (h - 2 * pad) * ((value - lo) / span)
        pts.append(f"{x:.1f},{y:.1f}")
    labels = []
    for i, row in enumerate(months):
        x = pad + (w - 2 * pad) * i / n
        labels.append(
            f'<text x="{x:.1f}" y="{h - 8}" text-anchor="middle" font-size="11" fill="#666">'
            f'{str(row.get("month") or "")[-2:]}月</text>'
        )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" height="180" role="img">'
        f'<polyline fill="none" stroke="#2b7dc0" stroke-width="2.5" points="{" ".join(pts)}"/>'
        + "".join(
            f'<circle cx="{p.split(",")[0]}" cy="{p.split(",")[1]}" r="3.5" fill="#2b7dc0"/>'
            for p in pts
        )
        + "".join(labels)
        + "</svg>"
    )


def mock_report_html(customer: dict[str, Any], *, source: str) -> str:
    months = customer.get("months") or []
    orders = customer.get("orders") or []
    ytd = float(customer.get("ytd") or 0)
    target = float(customer.get("annual_target") or 0)
    rate = (ytd / target * 100) if target else 0
    order_rows = "".join(
        f"<tr><td>{x.get('no')}</td><td>{x.get('date')}</td>"
        f"<td class='num'>{float(x.get('amount') or 0):,.0f}</td>"
        f"<td>{x.get('status')}</td></tr>"
        for x in orders
    )
    month_rows = "".join(
        f"<tr><td>{x.get('month')}</td><td class='num'>{float(x.get('amount') or 0):,.0f}</td></tr>"
        for x in months
    )
    hint = (
        "本页为业务系统转存后的查看副本，员工不进入 Octop。"
        if source == "octop"
        else "未配置 Octop 时由业务系统本地生成演示报告。"
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8"/>
  <title>{customer.get("name")} · 客户分析</title>
  <style>
    body {{ margin:0; background:#fff; color:#333;
      font:13px/1.5 "Microsoft YaHei", SimSun, sans-serif; }}
    .bar {{ height:36px; background:#2b7dc0; color:#fff;
      display:flex; align-items:center; padding:0 14px; font-weight:700; }}
    .wrap {{ max-width:860px; margin:0 auto; padding:16px; }}
    h1 {{ font-size:18px; margin:8px 0 4px; }}
    .muted {{ color:#888; font-size:12px; }}
    table {{ width:100%; border-collapse:collapse; margin:10px 0 16px; }}
    th, td {{ border:1px solid #bfbfbf; padding:6px 8px; }}
    th {{ background:#f2f2f2; text-align:left; }}
    .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
    .kpi {{ display:flex; gap:12px; margin:12px 0; }}
    .kpi div {{ flex:1; border:1px solid #bfbfbf; padding:10px; background:#f7fbfe; }}
    .kpi b {{ display:block; font-size:18px; color:#1f639b; }}
  </style>
</head>
<body>
  <div class="bar">客户分析报告</div>
  <div class="wrap">
    <h1>{customer.get("name")}</h1>
    <p class="muted">{customer.get("customer_id")} · 负责人 {customer.get("owner")} · {hint}</p>
    <div class="kpi">
      <div>年目标<b>{target:,.0f}</b></div>
      <div>YTD<b>{ytd:,.0f}</b></div>
      <div>完成率<b>{rate:.1f}%</b></div>
      <div>等级<b>{customer.get("level")}</b></div>
    </div>
    <h2>近 6 个月销售趋势</h2>
    {_svg_polyline(months)}
    <table>
      <thead><tr><th>月份</th><th>金额（元）</th></tr></thead>
      <tbody>{month_rows}</tbody>
    </table>
    <h2>近期订单</h2>
    <table>
      <thead><tr><th>订单号</th><th>日期</th><th>金额</th><th>状态</th></tr></thead>
      <tbody>{order_rows}</tbody>
    </table>
    <h2>说明</h2>
    <p>{customer.get("notes") or "—"}</p>
  </div>
</body>
</html>
"""


def mock_analyze(customer: dict[str, Any]) -> dict[str, Any]:
    ytd = float(customer.get("ytd") or 0)
    target = float(customer.get("annual_target") or 0)
    rate = (ytd / target * 100) if target else 0
    risks: list[str] = []
    if rate < 50:
        risks.append(f"年度目标完成率仅 {rate:.1f}%，进度落后。")
    if any("逾期" in str(x.get("status") or "") for x in (customer.get("orders") or [])):
        risks.append("存在逾期回款订单，建议跟进账期。")
    suggestion = "review" if risks else "pass"
    html = mock_report_html(customer, source="mock")
    file_info = _write_artifact(
        f"{customer['customer_id']}-analysis.html",
        html.encode("utf-8"),
        f"{customer['name']} 客户分析",
    )
    return {
        "source": "mock",
        "parse_ok": True,
        "customer_id": customer["customer_id"],
        "summary": (
            f"{customer['name']} 年目标 {target:,.0f} 元，YTD {ytd:,.0f} 元，"
            f"完成率 {rate:.1f}%。"
        ),
        "risks": risks or ["未发现明显经营异常（模拟规则）。"],
        "suggestion": suggestion,
        "suggestion_label": {"pass": "建议维持", "review": "建议跟进", "reject": "建议预警"}[
            suggestion
        ],
        "reason": "本地规则模拟。配置 .env 后由专家生成 HTML 报告。",
        "files": [file_info],
    }


def _prompt(customer: dict[str, Any]) -> str:
    cid = customer["customer_id"]
    path = f"outbound/{cid}-analysis.html"
    return (
        "你是企业内部客户经营分析助手。根据下面的客户档案 JSON 完成本次任务。\n"
        f"1. 在工作区写入一份自包含 HTML 报告，路径必须是 `{path}`。"
        "单文件、内联 CSS，用表格和 SVG（或纯 CSS）画出近 6 个月销售趋势，不要外链 JS/CSS。\n"
        "2. 写完后必须调用 send_file_to_user，file_path 用刚才的相对路径。\n"
        "3. 只再输出一个 JSON 对象，不要 Markdown 说明，字段必须是：\n"
        '{"summary":"一段中文摘要","risks":["风险1"],'
        '"suggestion":"pass 或 review 或 reject","reason":"判断理由",'
        f'"files":[{{"path":"{path}","filename":"{cid}-analysis.html","title":"客户分析报告"}}]}}\n'
        "suggestion：经营平稳用 pass；需跟进用 review；严重下滑或坏账用 reject。\n"
        f"客户档案：\n{json.dumps(customer, ensure_ascii=False, indent=2)}"
    )


def _files_from_parsed(parsed: dict[str, Any] | None) -> list[dict[str, str]]:
    if not parsed:
        return []
    raw = parsed.get("files")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or item.get("workspace_path") or "").strip()
        if not path:
            continue
        out.append(
            {
                "workspace_path": path.replace("\\", "/"),
                "filename": str(item.get("filename") or Path(path).name),
                "media_type": str(item.get("media_type") or ""),
                "title": str(item.get("title") or "客户分析报告"),
            }
        )
    return out


def _html_from_text(text: str) -> bytes | None:
    if not text:
        return None
    fence = _HTML_FENCE.search(text)
    if fence:
        return fence.group(1).strip().encode("utf-8")
    low = text.lower()
    start = low.find("<html")
    if start < 0:
        start = low.find("<!doctype html")
    if start < 0:
        return None
    return text[start:].strip().encode("utf-8")


@router.get("/api/customers")
async def list_customers() -> dict[str, Any]:
    rows = [
        {
            "customer_id": x["customer_id"],
            "name": x["name"],
            "owner": x["owner"],
            "region": x["region"],
            "level": x["level"],
            "status": x["status"],
            "ytd": x["ytd"],
            "annual_target": x["annual_target"],
            "last_visit": x["last_visit"],
        }
        for x in CUSTOMERS
    ]
    return {"items": rows}


@router.get("/api/customers/{customer_id}")
async def get_customer(customer_id: str) -> dict[str, Any]:
    return _customer(customer_id)


@router.get("/api/artifacts/{artifact_id}/{filename}")
async def get_artifact(artifact_id: str, filename: str) -> Response:
    folder = _artifact_dir(artifact_id)
    safe = _safe_filename(filename)
    path = folder / safe
    if not path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    data = path.read_bytes()
    mime = "text/html; charset=utf-8"
    if safe.lower().endswith(".md"):
        mime = "text/markdown; charset=utf-8"
    headers = {
        "Content-Security-Policy": (
            "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; base-uri 'none'"
        ),
        "X-Content-Type-Options": "nosniff",
    }
    return Response(content=data, media_type=mime, headers=headers)


@router.post("/api/customers/{customer_id}/analyze")
async def analyze_customer(
    customer_id: str, body: AnalyzeCustomerBody | None = None
) -> dict[str, Any]:
    customer = _customer(body.customer_id if body and body.customer_id else customer_id)
    cfg = _octop_cfg()
    if not (cfg["base"] and cfg["user"] and cfg["agent_id"]):
        return mock_analyze(customer)
    if not cfg["password"]:
        raise HTTPException(status_code=400, detail="已配置 Octop 地址但缺少 OCTOP_PASSWORD")
    try:
        token = await octop_login(cfg["base"], cfg["user"], cfg["password"])
        thread_id = await octop_new_thread(cfg["base"], token, cfg["agent_id"])
        outcome = await run_octop_turn(
            cfg["base"],
            token,
            cfg["agent_id"],
            thread_id,
            _prompt(customer),
        )
    except HTTPException:
        raise
    except (httpx.HTTPError, OSError, websockets.exceptions.WebSocketException) as exc:
        raise HTTPException(
            status_code=502, detail=f"连不上 Octop {cfg['base']}: {exc}"
        ) from exc

    parsed = _extract_json(outcome.text)
    labels = {"pass": "建议维持", "review": "建议跟进", "reject": "建议预警"}
    suggestion = str((parsed or {}).get("suggestion") or "review").lower()
    if suggestion not in labels:
        suggestion = "review"
    risks = (parsed or {}).get("risks") if parsed else []
    if not isinstance(risks, list):
        risks = [str(risks)] if risks else []
    risks = [str(x) for x in risks if str(x).strip()]

    refs = _files_from_parsed(parsed) + list(outcome.files)
    saved: list[dict[str, str]] = []
    seen: set[str] = set()
    for ref in refs:
        path = ref.get("workspace_path") or ""
        if not path or path in seen:
            continue
        seen.add(path)
        try:
            blob = await octop_download(cfg["base"], token, cfg["agent_id"], path)
        except HTTPException:
            continue
        if not blob:
            continue
        title = str(ref.get("title") or f"{customer['name']} 客户分析")
        saved.append(_write_artifact(ref.get("filename") or path, blob, title))

    if not saved:
        html = _html_from_text(outcome.text) or mock_report_html(
            customer, source="octop"
        ).encode("utf-8")
        saved.append(
            _write_artifact(
                f"{customer['customer_id']}-analysis.html",
                html,
                f"{customer['name']} 客户分析",
            )
        )

    return {
        "source": "octop",
        "parse_ok": bool(parsed),
        "thread_id": thread_id,
        "agent_id": cfg["agent_id"],
        "customer_id": customer["customer_id"],
        "summary": str((parsed or {}).get("summary") or "").strip()
        or f"{customer['name']} 分析已完成，请查看报告。",
        "risks": risks,
        "suggestion": suggestion,
        "suggestion_label": labels[suggestion],
        "reason": str((parsed or {}).get("reason") or "").strip(),
        "files": saved,
    }
