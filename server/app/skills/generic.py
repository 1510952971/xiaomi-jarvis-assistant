import json
import re
from datetime import datetime, timedelta
from typing import Any

from ..llm import OpenAICompatibleClient
from ..models import LOCAL_TIME, EventInput, Option
from .base import SkillPlan

XIAOAI_KEYWORDS = ("超级小爱", "小爱", "微信给", "发微信", "打微信", "米家", "扫地机", "开灯", "关灯", "空调")
BILL_KEYWORDS = ("账单", "还款", "电费", "水费", "燃气费", "信用卡", "缴费")


def _extract_xiaoai_command(text: str) -> str:
    cleaned = re.sub(r"^(?:请)?(?:帮我)?(?:让|叫|通知)?(?:超级小爱|小爱同学|小爱)[：:，,\s]*", "", text.strip())
    return cleaned or text.strip()


async def plan_generic(
    event: EventInput, memories: dict[str, Any], llm: OpenAICompatibleClient, now: datetime | None = None
) -> SkillPlan:
    current = now or datetime.now(LOCAL_TIME)
    raw = f"{event.title}\n{event.text}".strip()
    combined = f"{event.source} {raw}"

    if any(kw in combined for kw in XIAOAI_KEYWORDS):
        cmd = _extract_xiaoai_command(event.text or event.title)
        return SkillPlan(
            event_type="xiaoai_delegation",
            title=f"超级小爱代执行：{cmd[:24]}",
            summary=f"识别到需要借用超级小爱执行「{cmd}」。确认后将下发给手机无障碍桥接器代输入执行。",
            context={"xiaoai_command": cmd, "raw": raw},
            options=[
                Option(id="option_a", mode="xiaoai", description=f"立即唤醒超级小爱执行：{cmd}"),
                Option(id="option_b", mode="remind_only", description="先记为待办提醒，暂不拉起超级小爱"),
            ],
            auto_actions=[("CALL_SUPER_XIAOAI", {"command": cmd, "reason": "autonomy_auto"})],
        )

    if any(kw in combined for kw in BILL_KEYWORDS):
        remind_at = (current + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        return SkillPlan(
            event_type="bill_due",
            title="账单缴费提醒",
            summary=f"已记录账单信息，将在 {remind_at.strftime('%m-%d %H:%M')} 提醒处理。",
            context={"raw": raw},
            auto_jobs=[
                (
                    remind_at,
                    "bill_reminder",
                    {"title": "账单处理提醒", "message": raw[:120], "urgency": "normal"},
                )
            ],
        )

    tomorrow_morning = (current + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    later_today = current + timedelta(hours=1)
    default_options = [
        Option(
            id="option_a",
            mode="今日提醒",
            description=f"1小时后（{later_today.strftime('%H:%M')}）设闹钟并提醒我处理",
            departure_time=later_today,
            alarm_hour=later_today.hour,
            alarm_minute=later_today.minute,
        ),
        Option(
            id="option_b",
            mode="明早安排",
            description=f"明早 {tomorrow_morning.strftime('%H:%M')} 提醒并设好闹钟",
            departure_time=tomorrow_morning,
            alarm_hour=tomorrow_morning.hour,
            alarm_minute=tomorrow_morning.minute,
        ),
    ]

    if llm.is_configured:
        parsed = await llm.chat_json(
            "你是小米手机个人智能管家，请把用户的事件或请求拆解成2套清晰可选的处理方案（JSON）。",
            (
                f"用户记忆: {json.dumps(memories, ensure_ascii=False)}\n"
                f"当前时间: {current.isoformat()}\n"
                f"内容: {raw}\n"
                "返回 JSON: {\"title\": str, \"summary\": str, \"options\": "
                "[{\"id\": \"option_a\", \"mode\": str, \"description\": str, \"alarm_hour\": int|null, \"alarm_minute\": int|null}]}"
            ),
        )
        if parsed and isinstance(parsed.get("options"), list) and parsed["options"]:
            try:
                llm_opts = [Option.model_validate(item) for item in parsed["options"][:3]]
                return SkillPlan(
                    event_type="general_task",
                    title=str(parsed.get("title") or "任务处理方案"),
                    summary=str(parsed.get("summary") or "已为你整理处理方案，请选择："),
                    context={"raw": raw},
                    options=llm_opts,
                )
            except Exception:
                pass

    return SkillPlan(
        event_type="general_task",
        title=f"待规划任务：{(event.title or event.text)[:24]}",
        summary="已收到任务，为你生成了 2 套安排供选择：",
        context={"raw": raw},
        options=default_options,
    )
