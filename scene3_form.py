"""Scene 3: AI form filling — interpret NL into leave-request fields, OA validates."""

from __future__ import annotations

import json
import os
import secrets
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import websockets
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app import _extract_json, _octop_cfg, octop_login, octop_new_thread, octop_turn

router = APIRouter()

FORM_TYPE = "leave_request"
SCHEMA_VERSION = "1.0"
TZ = ZoneInfo(os.environ.get("OCTOP_FORM_TIMEZONE", "Asia/Shanghai"))

LEAVE_OPTIONS = [
    {"value": "annual_leave", "label": "年假"},
    {"value": "personal_leave", "label": "事假"},
    {"value": "sick_leave", "label": "病假"},
]
LEAVE_VALUES = {x["value"] for x in LEAVE_OPTIONS}

# OA filling conventions. Authoritative here (BFF/OA), not in an Octop Skill.
LEAVE_SLOT_OPTIONS = [
    {"value": "morning", "label": "上午"},
    {"value": "afternoon", "label": "下午半天"},
    {"value": "full_day", "label": "全天"},
]
LEAVE_SLOT_VALUES = {x["value"] for x in LEAVE_SLOT_OPTIONS}
LEAVE_TIME_RULES: dict[str, Any] = {
    "timezone": "Asia/Shanghai",
    "workday_hours": 8,
    "half_day_max_hours": 4,
    "work_hours": {
        "morning": {"start_time": "09:00", "end_time": "12:30", "hours": 3.5},
        "afternoon_work": {"start_time": "13:45", "end_time": "18:15", "hours": 4.5},
    },
    "slots": {
        "morning": {
            "start_time": "09:00",
            "end_time": "12:30",
            "duration_days": 0.5,
            "note": "上午班次 3.5 小时，不足 4 小时仍按 0.5 天计。",
        },
        "afternoon": {
            "start_time": "14:15",
            "end_time": "18:15",
            "duration_days": 0.5,
            "note": "下午班次 13:45-18:15 为 4.5 小时，超过 4 小时会记 1 天；请下午半天必须 14:15-18:15。",
        },
        "full_day": {
            "start_time": "09:00",
            "end_time": "18:15",
            "duration_days": 1,
            "note": "全天按 1 天/自然日计。",
        },
    },
}

DT_FMT = "%Y-%m-%d %H:%M"
ALLOWED_FIELDS = {
    "leave_type",
    "start_at",
    "end_at",
    "reason",
}
REQUIRED_FIELDS = ("leave_type", "start_at", "end_at", "reason")

LEAVE_SCHEMA: dict[str, Any] = {
    "form_type": FORM_TYPE,
    "schema_version": SCHEMA_VERSION,
    "fields": [
        {
            "name": "leave_type",
            "type": "enum",
            "required": True,
            "options": LEAVE_OPTIONS,
        },
        {
            "name": "start_at",
            "type": "datetime",
            "required": True,
            "format": "YYYY-MM-DD HH:MM",
            "example": "2026-12-22 09:00",
        },
        {
            "name": "end_at",
            "type": "datetime",
            "required": True,
            "format": "YYYY-MM-DD HH:MM",
            "example": "2026-12-22 12:30",
        },
        {
            "name": "reason",
            "type": "string",
            "required": True,
            "max_length": 500,
        },
    ],
}

# Demo balances (calendar days, inclusive).
ANNUAL_BALANCE = {"liwei": 5, "zhangsan": 0, "wangwu": 2}

_drafts: dict[str, dict[str, Any]] = {}
_submits: dict[str, dict[str, Any]] = {}


class InterpretBody(BaseModel):
    form_type: str = FORM_TYPE
    schema_version: str = SCHEMA_VERSION
    input_text: str = Field(min_length=1, max_length=2000)
    draft_id: str | None = None


class SubmitBody(BaseModel):
    draft_id: str
    fields: dict[str, Any]


def _form_agent_id(cfg: dict[str, str]) -> str:
    return os.environ.get("OCTOP_FORM_AGENT_ID", "").strip() or cfg["agent_id"]


def _demo_user(header: str | None) -> str:
    return (header or "").strip() or os.environ.get("DEMO_OA_USER", "").strip() or "liwei"


def _today() -> date:
    return datetime.now(TZ).date()


def _octop_live(cfg: dict[str, str]) -> bool:
    return bool(cfg["base"] and cfg["user"] and cfg["password"] and _form_agent_id(cfg))


def _parse_iso_date(raw: Any) -> date | None:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    dt = _parse_oa_dt(raw)
    return dt.date() if dt else None


def _parse_hhmm(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if " " in text:
        text = text.split(" ")[-1]
    if "T" in text:
        text = text.split("T")[-1]
    if len(text) >= 5 and text[2] == ":":
        text = text[:5]
    try:
        hh, mm = text.split(":")
        hour, minute = int(hh), int(mm)
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def _parse_oa_dt(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw.replace(second=0, microsecond=0)
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("T", " ")
    if len(text) >= 16:
        try:
            return datetime.strptime(text[:16], DT_FMT)
        except ValueError:
            pass
    if len(text) >= 10:
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d")
        except ValueError:
            return None
    return None


def _fmt_oa_dt(dt: datetime) -> str:
    return dt.strftime(DT_FMT)


def _combine_dt(date_part: Any, time_hhmm: str) -> datetime | None:
    d = _parse_iso_date(date_part)
    t = _parse_hhmm(time_hhmm)
    if not d or not t:
        return None
    hh, mm = (int(x) for x in t.split(":"))
    return datetime(d.year, d.month, d.day, hh, mm)


def inclusive_days(start: date, end: date) -> int:
    return (end - start).days + 1


def infer_leave_slot(fields: dict[str, Any]) -> str | None:
    slot = fields.get("leave_slot")
    if slot in LEAVE_SLOT_VALUES:
        return str(slot)
    start_dt = _parse_oa_dt(fields.get("start_at"))
    end_dt = _parse_oa_dt(fields.get("end_at"))
    if not start_dt or not end_dt:
        return None
    start_t = start_dt.strftime("%H:%M")
    end_t = end_dt.strftime("%H:%M")
    for name, spec in LEAVE_TIME_RULES["slots"].items():
        if start_t == spec["start_time"] and end_t == spec["end_time"]:
            return name
    if start_t == "13:45" and end_t == "18:15":
        return "full_day"
    return None


def apply_oa_time_rules(fields: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """OA maps 上午/下午 to canonical datetimes. leave_slot is internal only."""
    notes: list[str] = []
    slot = infer_leave_slot(fields)
    start_dt = _parse_oa_dt(fields.get("start_at"))
    end_dt = _parse_oa_dt(fields.get("end_at"))
    explicit_slot = fields.get("leave_slot") in LEAVE_SLOT_VALUES
    if slot is None or start_dt is None:
        fields.pop("leave_slot", None)
        return fields, notes
    if explicit_slot:
        spec = LEAVE_TIME_RULES["slots"][slot]
        end_day = end_dt.date() if end_dt else start_dt.date()
        prev_start = _fmt_oa_dt(start_dt)
        prev_end = _fmt_oa_dt(end_dt) if end_dt else None
        new_start = _combine_dt(start_dt.date(), spec["start_time"])
        new_end = _combine_dt(end_day, spec["end_time"])
        if new_start and new_end:
            fields["start_at"] = _fmt_oa_dt(new_start)
            fields["end_at"] = _fmt_oa_dt(new_end)
            if prev_end and (prev_start, prev_end) != (fields["start_at"], fields["end_at"]):
                notes.append(
                    f"已按 OA 规则将时间调整为 {fields['start_at']} 至 {fields['end_at']}。"
                )
    if (
        start_dt.strftime("%H:%M") == "13:45"
        and end_dt
        and end_dt.strftime("%H:%M") == "18:15"
        and start_dt.date() == end_dt.date()
    ):
        notes.append("13:45-18:15 超过 4 小时，已按 1 天而不是 0.5 天计。")
    fields.pop("leave_slot", None)
    return fields, notes


def compute_duration_days(fields: dict[str, Any]) -> float | None:
    start = _parse_oa_dt(fields.get("start_at"))
    end = _parse_oa_dt(fields.get("end_at"))
    if not start or not end or end <= start:
        return None
    if start.date() != end.date():
        return float(inclusive_days(start.date(), end.date()))
    mins = int((end - start).total_seconds() // 60)
    if mins > LEAVE_TIME_RULES["half_day_max_hours"] * 60:
        return 1.0
    return 0.5


def sanitize_fields(raw: Any) -> tuple[dict[str, Any], list[str]]:
    """Keep schema whitelist only. Return (fields, unknown_rejected)."""
    if not isinstance(raw, dict):
        return {}, []
    unknown: list[str] = []
    out: dict[str, Any] = {}
    date_bits: dict[str, Any] = {}
    time_bits: dict[str, Any] = {}
    for key, val in raw.items():
        if key in {
            "duration_days",
            "start_date",
            "end_date",
            "start_time",
            "end_time",
            "leave_slot",
        }:
            if key in {"start_date", "end_date"}:
                date_bits[key] = val
            elif key in {"start_time", "end_time"}:
                time_bits[key] = val
            elif key == "leave_slot" and str(val) in LEAVE_SLOT_VALUES:
                out["leave_slot"] = str(val)
            continue
        if key not in ALLOWED_FIELDS:
            unknown.append(str(key))
            continue
        if val is None or val == "":
            continue
        if key == "leave_type":
            if str(val) not in LEAVE_VALUES:
                continue
            out[key] = str(val)
        elif key in {"start_at", "end_at"}:
            dt = _parse_oa_dt(val)
            if dt:
                out[key] = _fmt_oa_dt(dt)
        elif key == "reason":
            text = str(val).strip()[:500]
            if text:
                out[key] = text
    if "start_at" not in out:
        dt = _combine_dt(date_bits.get("start_date"), time_bits.get("start_time") or "00:00")
        if dt is None:
            dt = _parse_oa_dt(date_bits.get("start_date"))
        if dt:
            out["start_at"] = _fmt_oa_dt(dt)
    if "end_at" not in out:
        dt = _combine_dt(date_bits.get("end_date"), time_bits.get("end_time") or "00:00")
        if dt is None:
            dt = _parse_oa_dt(date_bits.get("end_date"))
        if dt:
            out["end_at"] = _fmt_oa_dt(dt)
    return out, unknown


def oa_validate(fields: dict[str, Any], user_id: str) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    start = _parse_oa_dt(fields.get("start_at"))
    end = _parse_oa_dt(fields.get("end_at"))
    today = _today()
    if start and start.date() < today:
        errors.append({"field": "start_at", "message": "开始时间不能早于今天（OA 规则）。"})
    if start and end and end <= start:
        errors.append({"field": "end_at", "message": "结束时间必须晚于开始时间。"})
    days = compute_duration_days(fields)
    if fields.get("leave_type") == "annual_leave" and days is not None:
        bal = float(ANNUAL_BALANCE.get(user_id, 0))
        if days > bal:
            errors.append(
                {
                    "field": "leave_type",
                    "message": f"年假余额不足：本次 {days:g} 天，可用 {bal:g} 天（OA 模拟规则）。",
                }
            )
    return errors


def build_interpret_prompt(text: str, *, today: date) -> str:
    schema = json.dumps(LEAVE_SCHEMA, ensure_ascii=False)
    rules = json.dumps(LEAVE_TIME_RULES, ensure_ascii=False)
    return (
        "你是 OA 请假录单转换器。根据员工自然语言、表单 Schema 和 OA 请假时段规则，"
        "只输出一个 JSON 对象，不要 Markdown、不要解释。\n"
        "字段必须是：form_type, schema_version, fields, missing_fields, "
        "clarification_questions, notes。\n"
        f"form_type 必须是 {FORM_TYPE}，schema_version 必须是 {SCHEMA_VERSION}。\n"
        "fields 只允许 Schema 中的 name；leave_type 必须是枚举 value 而不是中文标签。\n"
        "不要返回 leave_slot。开始/结束用 start_at、end_at，格式 YYYY-MM-DD HH:MM，"
        "例如 2026-12-22 09:00。不要只给日期。\n"
        "相对日期（明天、下周一）按当前日期解析。\n"
        "时间必须使用本次请求给出的 OA 规则，不要用通用常识替换：\n"
        "- 「上午」「早上」→ start_at 当天 09:00，end_at 当天 12:30（不足 4 小时仍算 0.5 天）。\n"
        "- 「下午」「下午半天」→ start_at 当天 14:15，end_at 当天 18:15。"
        "不要填 13:45-18:15（那是 4.5 小时，会变成 1 天）。\n"
        "- 「全天」「一天」或未提上下午的整天/跨天 → start_at 首日 09:00，end_at 末日 18:15。\n"
        "不要返回 duration_days，天数由 OA 按开始/结束时间计算。\n"
        "不确定或缺失的必填项不要编造，写入 missing_fields 并给出 clarification_questions。\n"
        f"当前日期：{today.isoformat()}  时区：Asia/Shanghai\n"
        f"表单 Schema：\n{schema}\n"
        f"OA 请假时段规则：\n{rules}\n"
        f"员工描述：\n{text.strip()}"
    )


def mock_interpret(text: str, today: date) -> dict[str, Any]:
    """Minimal local fallback when Octop is not configured."""
    t = text.strip()
    fields: dict[str, Any] = {}
    missing: list[str] = []
    questions: list[str] = []
    notes = ["本页模拟解析，未调用 Octop。"]
    if "年假" in t:
        fields["leave_type"] = "annual_leave"
    elif "事假" in t:
        fields["leave_type"] = "personal_leave"
    elif "病假" in t:
        fields["leave_type"] = "sick_leave"
    else:
        missing.append("leave_type")
        questions.append("请问要申请哪种假别（年假/事假/病假）？")
    start_day: date | None = None
    end_day: date | None = None
    if "明天" in t:
        start_day = today + timedelta(days=1)
        end_day = start_day
    elif "下周一" in t:
        d = today
        while d.weekday() != 0:
            d += timedelta(days=1)
        if d <= today:
            d += timedelta(days=7)
        days = 2 if "两天" in t else 1
        if "到周三" in t or "至周三" in t:
            days = 3
        start_day = d
        end_day = d + timedelta(days=days - 1)
    else:
        missing.extend(["start_at", "end_at"])
        questions.append("请问从哪一天开始请假？请到哪一天？")
    slot = None
    if "上午" in t or "早上" in t:
        slot = "morning"
    elif "下午" in t:
        slot = "afternoon"
    elif "两天" in t or "三天" in t or "到周三" in t or "至周三" in t or "全天" in t or "一天" in t:
        slot = "full_day"
    elif start_day and end_day and start_day != end_day:
        slot = "full_day"
    elif start_day:
        missing.extend([x for x in ("start_at", "end_at") if x not in missing])
        questions.append("请问是上午 09:00-12:30、下午半天 14:15-18:15，还是全天 09:00-18:15？")
    if start_day and end_day and slot in LEAVE_TIME_RULES["slots"]:
        spec = LEAVE_TIME_RULES["slots"][slot]
        start_dt = _combine_dt(start_day, spec["start_time"])
        end_dt = _combine_dt(end_day, spec["end_time"])
        if start_dt and end_dt:
            fields["start_at"] = _fmt_oa_dt(start_dt)
            fields["end_at"] = _fmt_oa_dt(end_dt)
    reason = t
    for token in (
        "明天请一天年假",
        "下周一请两天年假",
        "帮我请一天假",
        "明天请上午年假",
        "明天下午请半天事假",
    ):
        reason = reason.replace(token, "")
    reason = reason.strip("，。 ,")
    if reason and "请" not in reason[:2]:
        fields["reason"] = reason[:500]
    if "reason" not in fields:
        if "家里" in t or "个人" in t or "办事" in t:
            fields["reason"] = t[:500]
        else:
            missing.append("reason")
            questions.append("请补充请假事由。")
    missing = [x for x in missing if x not in fields]
    return {
        "form_type": FORM_TYPE,
        "schema_version": SCHEMA_VERSION,
        "fields": fields,
        "missing_fields": missing,
        "clarification_questions": questions,
        "notes": notes,
    }


def _new_draft_id() -> str:
    return f"draft_{secrets.token_hex(8)}"


def _public_draft(draft: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    body = {
        "draft_id": draft["draft_id"],
        "form_type": FORM_TYPE,
        "schema_version": SCHEMA_VERSION,
        "source": draft.get("source"),
        "agent_id": draft.get("agent_id"),
        "thread_id": draft.get("thread_id"),
        "submitted": bool(draft.get("submitted")),
    }
    body.update(extra)
    return body


@router.get("/api/ai/form-drafts/schema")
async def get_form_schema(
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> dict[str, Any]:
    user_id = _demo_user(x_demo_user)
    return {
        "schema": LEAVE_SCHEMA,
        "leave_time_rules": LEAVE_TIME_RULES,
        "current_date": _today().isoformat(),
        "timezone": "Asia/Shanghai",
        "annual_balance_days": ANNUAL_BALANCE.get(user_id, 0),
        "user_id": user_id,
        "form_agent_id": _form_agent_id(_octop_cfg()) or None,
        "octop_live": _octop_live(_octop_cfg()),
    }


@router.post("/api/ai/form-drafts/interpret")
async def interpret_form(
    body: InterpretBody,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> dict[str, Any]:
    user_id = _demo_user(x_demo_user)
    if body.form_type != FORM_TYPE or body.schema_version != SCHEMA_VERSION:
        raise HTTPException(status_code=400, detail="不支持的 form_type 或 schema_version")
    cfg = _octop_cfg()
    agent_id = _form_agent_id(cfg)
    today = _today()

    draft: dict[str, Any] | None = None
    if body.draft_id:
        draft = _drafts.get(body.draft_id)
        if not draft:
            raise HTTPException(status_code=404, detail="草稿不存在")
        if draft["user_id"] != user_id:
            raise HTTPException(status_code=403, detail="无权访问该草稿")
        if draft.get("submitted"):
            raise HTTPException(status_code=409, detail="该草稿已提交")

    parsed: dict[str, Any] | None
    source = "mock"
    thread_id: str | None = draft.get("thread_id") if draft else None

    if _octop_live(cfg):
        try:
            token = await octop_login(cfg["base"], cfg["user"], cfg["password"])
            if not thread_id:
                thread_id = await octop_new_thread(cfg["base"], token, agent_id)
            raw = await octop_turn(
                cfg["base"],
                token,
                agent_id,
                thread_id,
                build_interpret_prompt(body.input_text, today=today),
            )
            parsed = _extract_json(raw)
            source = "octop"
        except HTTPException:
            raise
        except (httpx.HTTPError, OSError, websockets.exceptions.WebSocketException) as exc:
            raise HTTPException(
                status_code=502,
                detail=f"连不上 Octop {cfg['base']}: {exc}",
            ) from exc
    else:
        parsed = mock_interpret(body.input_text, today)
        thread_id = thread_id or f"mock_thr_{secrets.token_hex(6)}"

    if not parsed:
        if not draft:
            draft_id = _new_draft_id()
            draft = {
                "draft_id": draft_id,
                "user_id": user_id,
                "agent_id": agent_id,
                "thread_id": thread_id,
                "source": source,
                "submitted": False,
                "fields": {},
            }
            _drafts[draft_id] = draft
        return _public_draft(
            draft,
            {
                "status": "failed",
                "fields": {},
                "missing_fields": list(REQUIRED_FIELDS),
                "clarification_questions": [],
                "validation_errors": [],
                "notes": ["专家未返回可解析的 JSON，页面不展示原始对话。"],
            },
        )

    if parsed.get("form_type") not in (None, FORM_TYPE) or parsed.get("schema_version") not in (
        None,
        SCHEMA_VERSION,
    ):
        # Wrong contract — reject unsafe payload.
        if not draft:
            draft_id = _new_draft_id()
            draft = {
                "draft_id": draft_id,
                "user_id": user_id,
                "agent_id": agent_id,
                "thread_id": thread_id,
                "source": source,
                "submitted": False,
                "fields": {},
            }
            _drafts[draft_id] = draft
        return _public_draft(
            draft,
            {
                "status": "failed",
                "fields": {},
                "missing_fields": [],
                "clarification_questions": [],
                "validation_errors": [
                    {
                        "field": "form_type",
                        "message": "专家返回的 form_type/schema_version 与本次请求不一致，已拒绝。",
                    }
                ],
                "notes": [],
            },
        )

    fields, unknown = sanitize_fields(parsed.get("fields"))
    fields, time_notes = apply_oa_time_rules(fields)
    missing_raw = parsed.get("missing_fields")
    missing = [str(x) for x in missing_raw] if isinstance(missing_raw, list) else []
    missing = [x for x in missing if x in ALLOWED_FIELDS and x not in fields]
    for req in REQUIRED_FIELDS:
        if req not in fields and req not in missing:
            missing.append(req)
    questions_raw = parsed.get("clarification_questions")
    questions = [str(x) for x in questions_raw] if isinstance(questions_raw, list) else []
    notes_raw = parsed.get("notes")
    notes = [str(x) for x in notes_raw] if isinstance(notes_raw, list) else []
    notes.extend(time_notes)
    if unknown:
        notes.append("已忽略未定义字段：" + "、".join(unknown))
    duration = compute_duration_days(fields)
    if duration is not None:
        fields["duration_days"] = duration

    if not draft:
        draft_id = _new_draft_id()
        draft = {
            "draft_id": draft_id,
            "user_id": user_id,
            "agent_id": agent_id,
            "thread_id": thread_id,
            "source": source,
            "submitted": False,
            "fields": fields,
        }
        _drafts[draft_id] = draft
    else:
        draft["fields"] = fields
        draft["source"] = source
        draft["thread_id"] = thread_id

    if missing:
        return _public_draft(
            draft,
            {
                "status": "needs_clarification",
                "fields": fields,
                "missing_fields": missing,
                "clarification_questions": questions
                or [f"请补充：{', '.join(missing)}"],
                "validation_errors": [],
                "notes": notes,
            },
        )

    v_errors = oa_validate(fields, user_id)
    if v_errors:
        return _public_draft(
            draft,
            {
                "status": "validation_failed",
                "fields": fields,
                "missing_fields": [],
                "clarification_questions": [],
                "validation_errors": v_errors,
                "notes": notes,
            },
        )
    return _public_draft(
        draft,
        {
            "status": "ready_for_review",
            "fields": fields,
            "missing_fields": [],
            "clarification_questions": [],
            "validation_errors": [],
            "notes": notes,
        },
    )


@router.post("/api/ai/form-drafts/submit")
async def submit_form(
    body: SubmitBody,
    x_demo_user: str | None = Header(default=None, alias="X-Demo-User"),
) -> dict[str, Any]:
    user_id = _demo_user(x_demo_user)
    draft = _drafts.get(body.draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="草稿不存在")
    if draft["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="无权提交该草稿")
    if body.draft_id in _submits:
        return {**_submits[body.draft_id], "idempotent": True}

    fields, unknown = sanitize_fields(body.fields)
    if unknown:
        raise HTTPException(status_code=400, detail="含有未定义字段，已拒绝提交")
    fields, _time_notes = apply_oa_time_rules(fields)
    duration = compute_duration_days(fields)
    if duration is not None:
        fields["duration_days"] = duration
    for req in REQUIRED_FIELDS:
        if req not in fields:
            raise HTTPException(status_code=400, detail=f"缺少必填字段 {req}")
    errors = oa_validate(fields, user_id)
    if errors:
        raise HTTPException(status_code=400, detail=errors)

    record_id = f"LEAVE{datetime.now(TZ).strftime('%Y%m%d')}{secrets.token_hex(3).upper()}"
    record = {
        "status": "submitted_mock",
        "record_id": record_id,
        "draft_id": body.draft_id,
        "fields": fields,
        "mock": True,
        "message": "已写入 Demo 模拟请假记录，不是真实 OA 提交。",
    }
    draft["submitted"] = True
    _submits[body.draft_id] = record
    return {**record, "idempotent": False}