"""Scene 2: embedded AI chat assistant — BFF sessions and Octop multi-turn proxy."""

from __future__ import annotations

import json
import os
import secrets
import time
from typing import Any

import httpx
import websockets
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import _octop_cfg, iter_octop_turn, octop_login, octop_new_thread, octop_turn

router = APIRouter()

DEMO_CONTRACTS: dict[str, dict[str, Any]] = {
    "HT-2026-0088": {
        "contract_id": "HT-2026-0088",
        "title": "集团办公网络升级改造服务合同",
        "vendor": "深圳智网科技有限公司",
        "buyer": "深圳市芯智云信息技术有限公司",
        "amount_cny": 1_280_000,
        "sign_date": "2026-03-18",
        "status": "审批中",
        "allowed_users": ["liwei", "zhangsan"],
        "payment_terms": (
            "合同签订后 10 个工作日内支付 30% 预付款；设备到场验收合格后支付 40%；"
            "项目终验通过并提交全套竣工资料后 15 个工作日内支付 25% 尾款；"
            "剩余 5% 作为质保金，质保期满无重大故障后无息返还。"
        ),
        "acceptance": "终验标准以附件《验收测试大纲》为准；每延期 1 天，乙方按合同总额 0.3‰ 支付违约金，上限 5%。",
        "liability": "乙方违约造成甲方损失的，赔偿上限为当次直接损失，不含间接利润损失；甲方逾期付款按 LPR 1.5 倍计息。",
        "penalty_clause": "乙方交付逾期超过 30 日，甲方有权解除合同并要求支付合同总额 10% 违约金。",
    },
    "HT-2026-0099": {
        "contract_id": "HT-2026-0099",
        "title": "华东仓库货架采购合同",
        "vendor": "苏州仓配设备有限公司",
        "buyer": "深圳市芯智云信息技术有限公司",
        "amount_cny": 420_000,
        "sign_date": "2026-04-02",
        "status": "起草",
        "allowed_users": ["wangwu"],
        "payment_terms": "货到验收合格后 60 天内一次性付款。",
        "acceptance": "货到 7 日内完成数量与外观验收。",
        "liability": "质量缺陷由乙方 48 小时内更换；延误交付按日 0.5‰ 计违约金。",
        "penalty_clause": "质保期 12 个月，人为损坏除外。",
    },
}

_sessions: dict[str, dict[str, Any]] = {}


class CreateChatSessionBody(BaseModel):
    business_type: str = Field(default="contract")
    business_id: str = Field(default="HT-2026-0088")


class ChatMessageBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _chat_agent_id(cfg: dict[str, str]) -> str:
    chat = os.environ.get("OCTOP_CHAT_AGENT_ID", "").strip()
    return chat or cfg["agent_id"]


def _demo_user(header: str | None) -> str:
    user = (header or "").strip() or os.environ.get("DEMO_OA_USER", "").strip() or "liwei"
    return user


def _assert_contract_access(user_id: str, contract_id: str) -> dict[str, Any]:
    row = DEMO_CONTRACTS.get(contract_id)
    if not row:
        raise HTTPException(status_code=404, detail="合同不存在")
    allowed = row.get("allowed_users") or []
    if user_id not in allowed:
        raise HTTPException(status_code=403, detail="当前员工无权查看该合同")
    return row


def _public_contract(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract_id": row["contract_id"],
        "title": row["title"],
        "vendor": row["vendor"],
        "buyer": row["buyer"],
        "amount_cny": row["amount_cny"],
        "sign_date": row["sign_date"],
        "status": row["status"],
    }


def build_init_context(row: dict[str, Any], *, user_id: str) -> str:
    return (
        "【业务系统初始化上下文 — 不是员工问题，仅供建立背景】\n"
        f"业务系统：OA\n"
        f"业务场景：合同审批\n"
        f"当前单据：{row['contract_id']}\n"
        f"合同名称：{row['title']}\n"
        f"发起人/查看员工：{user_id}\n"
        f"助手用途：协助审批人理解合同条款并识别风险。\n"
        "详细合同条款：若员工提问涉及付款、验收、违约等，业务系统会通过受控接口按需附带条款摘要。\n"
        "约束：只提供分析建议，不代替审批人作出审批决定，不修改单据。\n"
        "请用一两句话确认已理解上述背景，等待员工提问；不要提前做完整风险报告。"
    )


def _needs_contract_detail(text: str) -> bool:
    keys = (
        "付款",
        "支付",
        "验收",
        "违约",
        "责任",
        "质保",
        "条款",
        "风险",
        "延期",
        "合同",
        "金额",
        "预付款",
        "尾款",
    )
    return any(k in text for k in keys)


def _business_detail_block(row: dict[str, Any]) -> str:
    return (
        "【业务系统按需提供的合同条款摘要 — 已通过权限校验】\n"
        f"合同编号：{row['contract_id']}\n"
        f"付款条款：{row['payment_terms']}\n"
        f"验收条款：{row['acceptance']}\n"
        f"违约责任：{row['liability']}\n"
        f"其他：{row['penalty_clause']}"
    )


def _compose_user_turn(session: dict[str, Any], employee_text: str) -> str:
    row = DEMO_CONTRACTS[session["business_id"]]
    body = employee_text.strip()
    if _needs_contract_detail(body):
        return f"{body}\n\n{_business_detail_block(row)}"
    return body


def _new_conversation_id() -> str:
    return f"conv_{secrets.token_hex(8)}"


def _octop_live(cfg: dict[str, str]) -> bool:
    return bool(cfg["base"] and cfg["user"] and _chat_agent_id(cfg) and cfg["password"])


def _get_session(conversation_id: str, user_id: str) -> dict[str, Any]:
    session = _sessions.get(conversation_id)
    if not session:
        raise HTTPException(status_code=404, detail="对话不存在")
    if session["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="无权访问该对话")
    if session.get("status") != "active":
        raise HTTPException(status_code=409, detail="对话已关闭")
    return session


def _mock_reply(session: dict[str, Any], text: str, *, init: bool = False) -> str:
    row = DEMO_CONTRACTS[session["business_id"]]
    if init:
        return (
            f"已了解：您正在审批合同 {row['contract_id']}（{row['title']}）。"
            "您可以询问付款条件、验收标准、违约责任等问题；需要条款细节时我会结合业务系统提供的数据作答。"
        )
    lower = text.lower()
    if "付款" in text or "支付" in text:
        return f"根据当前按需取得的付款条款：{row['payment_terms']}（模拟回复，未接 Octop。）"
    if "违约" in text or "责任" in text:
        return f"违约责任相关条款：{row['liability']}；违约解除：{row['penalty_clause']}（模拟。）"
    if "验收" in text or "延期" in text:
        return f"验收与延期：{row['acceptance']}（模拟。）"
    if "你好" in text or "hello" in lower:
        return "您好，我是合同审批助手（本页模拟模式）。请直接提问付款、验收或违约相关条款。"
    return (
        f"（模拟）已收到关于 {row['contract_id']} 的问题。请具体说明想了解付款、验收还是违约责任；"
        "配置 Octop 后将由固定企业专家在同一线程中多轮回答。"
    )


def _session_public(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "conversation_id": session["conversation_id"],
        "business_type": session["business_type"],
        "business_id": session["business_id"],
        "agent_id": session["agent_id"],
        "thread_id": session.get("thread_id"),
        "status": session["status"],
        "source": session["source"],
        "context_version": session["context_version"],
        "messages": list(session["messages"]),
    }


@router.get("/api/demo/contracts/{contract_id}")
async def get_demo_contract(
    contract_id: str,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> dict[str, Any]:
    user_id = _demo_user(x_demo_user)
    row = _assert_contract_access(user_id, contract_id)
    return _public_contract(row)


@router.post("/api/chat/sessions")
async def create_chat_session(
    body: CreateChatSessionBody,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> dict[str, Any]:
    user_id = _demo_user(x_demo_user)
    if body.business_type != "contract":
        raise HTTPException(status_code=400, detail="当前 Demo 仅支持 business_type=contract")
    row = _assert_contract_access(user_id, body.business_id)
    cfg = _octop_cfg()
    agent_id = _chat_agent_id(cfg)
    init_text = build_init_context(row, user_id=user_id)
    source = "mock"
    thread_id: str | None = f"mock_thr_{secrets.token_hex(6)}"
    welcome = _mock_reply({"business_id": body.business_id}, init_text, init=True)

    if _octop_live(cfg):
        try:
            token = await octop_login(cfg["base"], cfg["user"], cfg["password"])
            thread_id = await octop_new_thread(cfg["base"], token, agent_id)
            welcome = await octop_turn(
                cfg["base"], token, agent_id, thread_id, init_text
            )
            source = "octop"
        except HTTPException:
            raise
        except (httpx.HTTPError, OSError, websockets.exceptions.WebSocketException) as exc:
            raise HTTPException(
                status_code=502,
                detail=f"连不上 Octop {cfg['base']}: {exc}",
            ) from exc

    conversation_id = _new_conversation_id()
    session = {
        "conversation_id": conversation_id,
        "user_id": user_id,
        "business_type": body.business_type,
        "business_id": body.business_id,
        "agent_id": agent_id,
        "thread_id": thread_id,
        "status": "active",
        "source": source,
        "context_version": "v1",
        "created_at": time.time(),
        "messages": [
            {
                "role": "system",
                "content": f"已为合同 {body.business_id} 建立助手上下文（员工 {user_id}）。",
            },
            {"role": "assistant", "content": welcome.strip()},
        ],
    }
    _sessions[conversation_id] = session
    return _session_public(session)


@router.get("/api/chat/sessions/{conversation_id}")
async def get_chat_session(
    conversation_id: str,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> dict[str, Any]:
    user_id = _demo_user(x_demo_user)
    session = _get_session(conversation_id, user_id)
    return _session_public(session)


def _prepare_chat_turn(
    conversation_id: str, user_id: str, employee_text: str
) -> tuple[dict[str, Any], str, str]:
    session = _get_session(conversation_id, user_id)
    _assert_contract_access(user_id, session["business_id"])
    turn_text = _compose_user_turn(session, employee_text)
    session["messages"].append({"role": "user", "content": employee_text})
    return session, turn_text, str(session.get("thread_id") or "")


@router.post("/api/chat/sessions/{conversation_id}/messages")
async def post_chat_message(
    conversation_id: str,
    body: ChatMessageBody,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> dict[str, Any]:
    user_id = _demo_user(x_demo_user)
    session, turn_text, thread_id = _prepare_chat_turn(
        conversation_id, user_id, body.text.strip()
    )
    cfg = _octop_cfg()
    agent_id = session["agent_id"]

    if not _octop_live(cfg) or session["source"] == "mock":
        reply = _mock_reply(session, body.text.strip())
        session["messages"].append({"role": "assistant", "content": reply})
        return {
            "conversation_id": conversation_id,
            "source": "mock",
            "reply": reply,
            "messages": session["messages"],
        }

    try:
        token = await octop_login(cfg["base"], cfg["user"], cfg["password"])
        reply = await octop_turn(
            cfg["base"], token, agent_id, thread_id, turn_text
        )
    except HTTPException:
        raise
    except (httpx.HTTPError, OSError, websockets.exceptions.WebSocketException) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"连不上 Octop {cfg['base']}: {exc}",
        ) from exc
    session["source"] = "octop"
    session["messages"].append({"role": "assistant", "content": reply})
    return {
        "conversation_id": conversation_id,
        "source": "octop",
        "reply": reply,
        "messages": session["messages"],
    }


@router.post("/api/chat/sessions/{conversation_id}/messages/stream")
async def post_chat_message_stream(
    conversation_id: str,
    body: ChatMessageBody,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> StreamingResponse:
    user_id = _demo_user(x_demo_user)
    session, turn_text, thread_id = _prepare_chat_turn(
        conversation_id, user_id, body.text.strip()
    )
    cfg = _octop_cfg()
    agent_id = session["agent_id"]

    async def event_stream():  # type: ignore[no-untyped-def]
        if not _octop_live(cfg) or session["source"] == "mock":
            reply = _mock_reply(session, body.text.strip())
            session["messages"].append({"role": "assistant", "content": reply})
            yield f"data: {json.dumps({'type': 'done', 'reply': reply, 'source': 'mock'}, ensure_ascii=False)}\n\n"
            return
        pieces: list[str] = []
        yield f"data: {json.dumps({'type': 'status', 'status': 'running'}, ensure_ascii=False)}\n\n"
        try:
            token = await octop_login(cfg["base"], cfg["user"], cfg["password"])
            async for piece in iter_octop_turn(
                cfg["base"], token, agent_id, thread_id, turn_text
            ):
                pieces.append(piece)
                yield f"data: {json.dumps({'type': 'token', 'content': piece}, ensure_ascii=False)}\n\n"
        except HTTPException as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc.detail)}, ensure_ascii=False)}\n\n"
            return
        except (httpx.HTTPError, OSError, websockets.exceptions.WebSocketException) as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"
            return
        reply = "".join(pieces).strip()
        session["source"] = "octop"
        session["messages"].append({"role": "assistant", "content": reply})
        yield f"data: {json.dumps({'type': 'done', 'reply': reply, 'source': 'octop'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")