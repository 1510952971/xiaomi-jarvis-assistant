import re
from datetime import datetime, timedelta
from typing import Any

from ..models import LOCAL_TIME, EventInput
from .base import SkillPlan

PARCEL_KEYWORDS = ("取件码", "菜鸟", "丰巢", "驿站", "快递柜", "已到达", "凭取件")


def matches_parcel(event: EventInput) -> bool:
    combined = f"{event.source} {event.title} {event.text}"
    return any(kw in combined for kw in PARCEL_KEYWORDS)


def plan_parcel(event: EventInput, memories: dict[str, Any], now: datetime | None = None) -> SkillPlan:
    current = now or datetime.now(LOCAL_TIME)
    raw = f"{event.title} {event.text}".strip()
    m = re.search(r"([A-Za-z0-9]{1,4}-[A-Za-z0-9]{1,4}-[A-Za-z0-9]{1,6}|取件码[：:\s]*([A-Za-z0-9-]+))", raw)
    code = (m.group(2) or m.group(1)) if m else "见通知详情"

    evening = current.replace(hour=18, minute=30, second=0, microsecond=0)
    if evening <= current:
        evening = current + timedelta(minutes=30)

    return SkillPlan(
        event_type="parcel_pickup",
        title=f"快递待取（{code}）",
        summary=f"已静默记录取件码 {code}，将在 {evening.strftime('%H:%M')} 提醒你取件。",
        context={"pickup_code": code, "raw": raw},
        auto_jobs=[
            (
                evening,
                "parcel_reminder",
                {"title": "下班顺路取快递", "message": f"别忘了取快递，取件码：{code}", "urgency": "normal"},
            )
        ],
        memory_updates={"last_parcel": ({"code": code, "raw": raw, "recorded_at": current.isoformat()}, "life")},
    )
