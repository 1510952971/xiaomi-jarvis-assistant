import json
import re
from datetime import datetime, timedelta
from typing import Any

from ..llm import OpenAICompatibleClient
from ..models import LOCAL_TIME, EventInput, Option
from .base import SkillPlan

TRAVEL_KEYWORDS = (
    "12306",
    "高铁",
    "动车",
    "火车",
    "车票",
    "发车",
    "检票",
    "开往",
)


RAIL_CODE = r"(?<![A-Z0-9])[GDCKZ][0-9]{1,4}(?![A-Z0-9])"
FLIGHT_CODE = r"(?<![A-Z0-9])[A-Z]{2}[0-9]{3,4}(?![A-Z0-9])"
FLIGHT_KEYWORDS = ("机票", "航班", "机场", "登机", "起飞", "飞往", "航旅纵横")
DATE = re.compile(
    r"(?<!\d)(?:(?P<year>\d{4})[-/年])?(?P<month>\d{1,2})[-/月]"
    r"(?P<day>\d{1,2})(?:[日号]|(?!\d|[:：]))"
)
DAY_PERIOD = r"凌晨|早上|上午|中午|下午|傍晚|晚上|夜间|早|晚"
RELATIVE_DAY = re.compile(
    rf"(?P<day>后天|明天|明(?=早|晚)|今天|今(?=早|晚))\s*(?P<period>{DAY_PERIOD})?"
)
CLOCK = re.compile(
    r"(?<![A-Za-z0-9])(?P<hour>[0-9]{1,2})(?:[:：](?P<minute>[0-9]{2})"
    r"|[点時时](?:(?P<half>半)|(?P<spoken_minute>[0-9]{1,2})分?)?)(?![0-9])"
)
COMPACT_CLOCK = re.compile(r"\s*(?P<hour>[0-9]{1,2})(?P<minute>[0-9]{2})(?![0-9]|次|号)")


def matches_travel(event: EventInput) -> bool:
    combined = f"{event.source} {event.title} {event.text}".upper()
    return (
        any(keyword in combined for keyword in (*TRAVEL_KEYWORDS, *FLIGHT_KEYWORDS))
        or bool(re.search(rf"{RAIL_CODE}|{FLIGHT_CODE}", combined))
    )


def _parse_clock(text: str, period: str | None, *, allow_compact: bool) -> tuple[int, int]:
    clock = CLOCK.search(text)
    if allow_compact:
        compact = COMPACT_CLOCK.match(text)
        if compact and (clock is None or compact.end() <= clock.start()):
            clock = compact
    if clock:
        parts = clock.groupdict()
        hour = int(parts["hour"])
        minute = 30 if parts.get("half") else int(parts.get("minute") or parts.get("spoken_minute") or 0)
        if 1 <= hour < 12 and period in ("中午", "下午", "傍晚", "晚上", "夜间", "晚"):
            if period != "中午" or hour <= 2:
                hour += 12
        elif hour == 12 and period == "凌晨":
            hour = 0
        if hour <= 23 and minute <= 59:
            return hour, minute
    if period in ("凌晨", "早上", "上午", "早"):
        return 8, 0
    if period in ("傍晚", "晚上", "夜间", "晚"):
        return 20, 0
    if period == "中午":
        return 12, 0
    return 14, 30


def _parse_departure_dt(text: str, now: datetime) -> datetime:
    date = DATE.search(text)
    if date:
        year, month, day = date.group("year", "month", "day")
        clock_text = text[date.end():].removeprefix("T")
        period = re.match(rf"\s*({DAY_PERIOD})", clock_text)
        if period:
            clock_text = clock_text[period.end():]
        hour, minute = _parse_clock(clock_text, period[1] if period else None, allow_compact=True)
        # Search through the next leap year for a yearless February 29.
        years = [int(year)] if year else range(now.year, min(now.year + 9, 10000))
        for candidate_year in years:
            try:
                departure = now.replace(
                    year=candidate_year, month=int(month), day=int(day),
                    hour=hour, minute=minute, second=0, microsecond=0,
                )
            except ValueError:
                continue
            if year or departure >= now:
                return departure

    relative = RELATIVE_DAY.search(text)
    day_offset = 1
    period = None
    clock_text = text
    if relative:
        day_offset = {"今": 0, "明": 1, "后": 2}[relative["day"][0]]
        period = relative["period"]
        clock_text = text[relative.end():]
    hour, minute = _parse_clock(clock_text, period, allow_compact=relative is not None)
    return (now + timedelta(days=day_offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)


def _extract_code(text: str, is_flight: bool) -> str:
    match = re.search(FLIGHT_CODE if is_flight else RAIL_CODE, text.upper())
    return match.group() if match else "行程班次"


def _extract_station(text: str, is_flight: bool) -> str:
    match = re.search(r"由([^\s，,、]+?)(?:开往|前往|出发|起飞|飞往)", text)
    if match:
        return match[1]
    if is_flight:
        airport = r"[\u4e00-\u9fff]+?机场(?:\s*T[0-9]+)?"
        match = re.search(rf"(?:出发机场|起飞机场)[:：]\s*({airport})", text)
        if match:
            return match[1]
        match = re.search(airport, text)
        if match:
            return re.split(r"从|在|是", match.group())[-1]
        return "出发机场"
    match = re.search(r"([^\s，,、]+?站)", text)
    return match[1] if match else "出发站"


def _build_default_options(
    departure: datetime, station: str, memories: dict[str, Any], is_flight: bool, buffer_min: int
) -> list[Option]:
    arrival_label = "到机场" if is_flight else "到站"
    waiting_label = "候机" if is_flight else "候车"
    preferred = str(memories.get("preferred_transit", "地铁"))

    subway_leave = departure - timedelta(minutes=buffer_min + 50)
    subway_alarm = subway_leave - timedelta(minutes=30)

    taxi_leave = departure - timedelta(minutes=buffer_min + 30)
    taxi_alarm = taxi_leave - timedelta(minutes=25)

    early_leave = departure - timedelta(minutes=buffer_min + 70)
    early_alarm = early_leave - timedelta(minutes=30)

    opt_a = Option(
        id="option_a",
        mode="地铁",
        description=(
            f"稳妥{preferred}方案：{subway_leave.strftime('%m-%d %H:%M')} 出发乘地铁前往{station}"
            f"（预计约50分钟，提前{buffer_min}分钟{arrival_label}，闹钟 {subway_alarm.strftime('%H:%M')}）"
        ),
        departure_time=subway_leave,
        alarm_hour=subway_alarm.hour,
        alarm_minute=subway_alarm.minute,
    )
    opt_b = Option(
        id="option_b",
        mode="打车",
        description=(
            f"省心打车方案：{taxi_leave.strftime('%m-%d %H:%M')} 打车直达{station}"
            f"（预计约30分钟，闹钟 {taxi_alarm.strftime('%H:%M')}，出发前自动复查路况）"
        ),
        departure_time=taxi_leave,
        alarm_hour=taxi_alarm.hour,
        alarm_minute=taxi_alarm.minute,
    )
    opt_c = Option(
        id="option_c",
        mode="提前兜底",
        description=(
            f"宽松富裕方案：{early_leave.strftime('%m-%d %H:%M')} 提前出发前往{station}"
            f"（多留20分钟{waiting_label}缓冲，闹钟 {early_alarm.strftime('%H:%M')}）"
        ),
        departure_time=early_leave,
        alarm_hour=early_alarm.hour,
        alarm_minute=early_alarm.minute,
    )
    if preferred == "打车":
        return [opt_b, opt_a, opt_c]
    return [opt_a, opt_b, opt_c]


async def plan_travel(
    event: EventInput, memories: dict[str, Any], llm: OpenAICompatibleClient, now: datetime | None = None
) -> SkillPlan:
    current = now or datetime.now(LOCAL_TIME)
    raw = f"{event.title}\n{event.text}".strip()
    departure = _parse_departure_dt(raw, current)
    classification_text = f"{event.source} {raw}".upper()
    is_flight = (
        bool(re.search(FLIGHT_CODE, classification_text))
        or (
            not re.search(RAIL_CODE, classification_text)
            and any(keyword in classification_text for keyword in FLIGHT_KEYWORDS)
        )
    )
    code = _extract_code(raw, is_flight)
    station = _extract_station(raw, is_flight)
    buffer_key, default_buffer = ("airport_buffer_minutes", 120) if is_flight else ("station_buffer_minutes", 45)
    buffer_min = int(memories.get(buffer_key, default_buffer))
    options = _build_default_options(departure, station, memories, is_flight, buffer_min)

    if llm.is_configured:
        prompt = (
            f"用户偏好记忆: {json.dumps(memories, ensure_ascii=False)}\n"
            f"当前时间: {current.isoformat()}\n"
            f"购票/行程文本: {raw}\n"
            f"班次出发时间: {departure.isoformat()}，出发地点: {station}。"
            f"生成方案时须提前{buffer_min}分钟抵达{station}。\n"
            "请返回 JSON: {\"title\": str, \"summary\": str, \"station\": str, "
            "\"options\": [{\"id\": \"option_a\", \"mode\": str, \"description\": str, "
            "\"departure_time\": ISO8601, \"alarm_hour\": int, \"alarm_minute\": int}]}"
        )
        parsed = await llm.chat_json(
            "你是小米手机个人出行管家，请基于用户购票信息生成2-3套可执行的中文出行方案。",
            prompt,
        )
        if parsed and isinstance(parsed.get("options"), list) and parsed["options"]:
            try:
                llm_options = [Option.model_validate(item) for item in parsed["options"][:3]]
                return SkillPlan(
                    event_type="travel_ticket",
                    title=str(parsed.get("title") or f"{code} 出行计划"),
                    summary=str(parsed.get("summary") or f"检测到 {code}（{departure.strftime('%m-%d %H:%M')}），请选择出行方案。"),
                    context={
                        "code": code,
                        "station": parsed.get("station") or station,
                        "departure_time": departure.isoformat(),
                        "raw": raw,
                    },
                    options=llm_options,
                )
            except Exception:
                pass

    return SkillPlan(
        event_type="travel_ticket",
        title=f"{code} 出行计划（{departure.strftime('%m-%d %H:%M')}）",
        summary=f"检测到 {code} 将于 {departure.strftime('%m月%d日 %H:%M')} 从{station}出发，为你准备了 {len(options)} 套方案，选定后将自动设好小米闹钟并开启出发前提醒。",
        context={
            "code": code,
            "station": station,
            "departure_time": departure.isoformat(),
            "raw": raw,
        },
        options=options,
    )
