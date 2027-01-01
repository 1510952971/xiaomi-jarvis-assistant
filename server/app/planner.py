import json
from datetime import datetime, timedelta
from typing import Any

from .db import Store, new_id, now_iso
from .llm import OpenAICompatibleClient
from .models import LOCAL_TIME, EventInput, Option, ReplanInput
from .rules import resolve_autonomy
from .skills.generic import plan_generic
from .skills.parcel import matches_parcel, plan_parcel
from .skills.travel import matches_travel, plan_travel
from .ws import DeviceHub


class TaskStateConflict(Exception):
    pass


async def _enqueue_and_broadcast(
    store: Store, hub: DeviceHub, task_id: str | None, action_type: str, payload: dict[str, Any]
) -> dict[str, Any]:
    action = store.create_device_action(task_id=task_id, action_type=action_type, payload=payload)
    await hub.broadcast_action(action)
    return action


async def ingest_event(
    event: EventInput,
    store: Store,
    llm: OpenAICompatibleClient,
    hub: DeviceHub,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.now(LOCAL_TIME)
    saved_event = store.create_event(event.type, event.source, event.title, event.text)
    memories = store.get_memory_map()

    if matches_travel(event):
        plan = await plan_travel(event, memories, llm, now=current)
    elif matches_parcel(event):
        plan = plan_parcel(event, memories, now=current)
    else:
        plan = await plan_generic(event, memories, llm, now=current)

    for mem_key, (mem_val, category) in plan.memory_updates.items():
        store.upsert_memory(mem_key, mem_val, category)

    autonomy, _ = resolve_autonomy(store, plan.event_type)
    options_dicts = [opt.model_dump(mode="json") for opt in plan.options]

    if autonomy == "ASK_APPROVAL" and options_dicts:
        task = store.create_task(
            event_id=saved_event["id"],
            title=plan.title,
            event_type=plan.event_type,
            status="waiting_approval",
            autonomy_level=autonomy,
            context=plan.context,
            options=options_dicts,
        )
        await _enqueue_and_broadcast(
            store,
            hub,
            task["id"],
            "SHOW_PLAN_NOTIFICATION",
            {
                "task_id": task["id"],
                "title": task["title"],
                "summary": plan.summary,
                "options": options_dicts,
            },
        )
        return {
            "event_id": saved_event["id"],
            "task_id": task["id"],
            "autonomy_level": autonomy,
            "status": task["status"],
            "summary": plan.summary,
            "task": task,
        }

    # AUTO or SCHEDULED execution without pausing for user selection
    task_status = "scheduled" if plan.auto_jobs else "completed"
    task = store.create_task(
        event_id=saved_event["id"],
        title=plan.title,
        event_type=plan.event_type,
        status=task_status,
        autonomy_level=autonomy,
        context=plan.context,
        options=options_dicts,
    )
    for action_type, payload in plan.auto_actions:
        full_payload = {"task_id": task["id"], **payload}
        await _enqueue_and_broadcast(store, hub, task["id"], action_type, full_payload)
    for run_at, job_type, payload in plan.auto_jobs:
        store.create_scheduled_job(task["id"], run_at.isoformat(timespec="seconds"), job_type, payload)

    return {
        "event_id": saved_event["id"],
        "task_id": task["id"],
        "autonomy_level": autonomy,
        "status": task["status"],
        "summary": plan.summary,
        "task": task,
    }


async def choose_task_option(
    task_id: str,
    option_id: str,
    store: Store,
    hub: DeviceHub,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    task = store.get_task(task_id)
    if not task:
        return None

    if task["status"] != "waiting_approval":
        raise TaskStateConflict(f"Task is {task['status']}; choosing requires waiting_approval")

    chosen = next((opt for opt in task["options"] if opt["id"] == option_id), None)
    if not chosen:
        raise ValueError(f"Unknown option_id: {option_id}")

    current = now or datetime.now(LOCAL_TIME)
    dep_dt = datetime.fromisoformat(chosen["departure_time"]) if chosen.get("departure_time") else None
    if dep_dt is not None and dep_dt.tzinfo is None:
        dep_dt = dep_dt.replace(tzinfo=LOCAL_TIME)
    final_status = "scheduled" if dep_dt is not None else "completed"
    with store._connect() as conn:
        updated = conn.execute(
            """UPDATE tasks SET status = ?, chosen_option_id = ?, updated_at = ?
               WHERE id = ? AND status = 'waiting_approval' AND options_json = ?""",
            (final_status, option_id, now_iso(), task_id, json.dumps(task["options"], ensure_ascii=False)),
        )
        if updated.rowcount == 0:
            raise TaskStateConflict("Task status or options changed during confirmation")
    updated_task = store.get_task(task_id)
    dispatched: list[dict[str, Any]] = []
    scheduled_jobs: list[dict[str, Any]] = []

    if chosen.get("alarm_hour") is not None and chosen.get("alarm_minute") is not None:
        alarm_action = store.create_device_action(
            task_id,
            "SET_ALARM",
            {
                "task_id": task_id,
                "hour": int(chosen["alarm_hour"]),
                "minute": int(chosen["alarm_minute"]),
                "message": f"{task['title']}（{chosen['mode']}）",
                "skip_ui": False,
            },
        )
        dispatched.append(alarm_action)

    if chosen.get("mode") == "xiaoai" and task["context"].get("xiaoai_command"):
        xiaoai_action = store.create_device_action(
            task_id,
            "CALL_SUPER_XIAOAI",
            {
                "task_id": task_id,
                "command": task["context"]["xiaoai_command"],
                "reason": "user_approved",
            },
        )
        dispatched.append(xiaoai_action)

    if dep_dt is not None:
        local_departure = dep_dt.astimezone(LOCAL_TIME)
        eve = (local_departure - timedelta(days=1)).replace(hour=21, minute=0, second=0, microsecond=0)
        if (
            task["event_type"] == "travel_ticket"
            and local_departure.date() > current.astimezone(LOCAL_TIME).date()
            and current < eve < dep_dt - timedelta(hours=2)
        ):
            scheduled_jobs.append(
                store.create_scheduled_job(
                    task_id,
                    eve.isoformat(timespec="seconds"),
                    "eve_reminder",
                    {
                        "title": f"明日出行准备：{task['title']}",
                        "message": "请备好证件、车票或登机凭证和随身物品，并查看明天的天气及着装建议。",
                        "urgency": "normal",
                    },
                )
            )

        pre_check = dep_dt - timedelta(minutes=30)
        if pre_check > current:
            scheduled_jobs.append(
                store.create_scheduled_job(
                    task_id,
                    pre_check.isoformat(timespec="seconds"),
                    "pre_departure_check",
                    {
                        "title": f"出发前30分钟复查：{task['title']}",
                        "message": f"即将按「{chosen['mode']}」出发，建议查看最新路况与天气。",
                        "urgency": "normal",
                    },
                )
            )

        depart_at = dep_dt if dep_dt > current else current + timedelta(minutes=1)
        scheduled_jobs.append(
            store.create_scheduled_job(
                task_id,
                depart_at.isoformat(timespec="seconds"),
                "departure_reminder",
                {
                    "title": f"该出发了：{task['title']}",
                    "message": chosen["description"],
                    "urgency": "high",
                },
            )
        )
    for action in dispatched:
        await hub.broadcast_action(action)

    return {
        "task": updated_task,
        "dispatched_actions": dispatched,
        "scheduled_jobs": scheduled_jobs,
    }


async def replan_task(
    task_id: str, change: ReplanInput, store: Store, hub: DeviceHub
) -> dict[str, Any] | None:
    shift = timedelta(minutes=change.delay_minutes - change.traffic_delay_minutes)
    changes = []
    if change.delay_minutes:
        changes.append(f"班次延误 {change.delay_minutes} 分钟")
    if change.traffic_delay_minutes:
        changes.append(f"路况预计多耗时 {change.traffic_delay_minutes} 分钟")
    summary = "，".join(changes)
    if change.reason:
        summary = f"{change.reason}。{summary}"
    summary += "，请选择新的出行方案。"

    # Commit the revised options, cancellation, and queued notification together.
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        task = store._row_to_task(row)
        if task["event_type"] != "travel_ticket" or task["status"] not in ("scheduled", "waiting_approval"):
            raise TaskStateConflict(f"Cannot replan {task['event_type']} task in {task['status']}")

        context = task["context"]
        revision = context.get("plan_revision", 0) + 1
        options = []
        for index, existing in enumerate(task["options"], start=1):
            option = Option.model_validate(existing)
            if option.departure_time is None:
                continue
            before = option.departure_time
            if before.tzinfo is None:
                before = before.replace(tzinfo=LOCAL_TIME)
            before = before.astimezone(LOCAL_TIME)
            option.departure_time = before + shift
            option.id = f"replan_{revision}_{index}"
            option.description = f"{option.mode}方案：{option.departure_time:%m-%d %H:%M} 出发。{summary}"
            if option.alarm_hour is not None and option.alarm_minute is not None:
                alarm = before.replace(hour=option.alarm_hour, minute=option.alarm_minute)
                if alarm > before:
                    alarm -= timedelta(days=1)
                alarm += shift
                option.alarm_hour, option.alarm_minute = alarm.hour, alarm.minute
                option.description += f"闹钟 {alarm:%H:%M}。"
            options.append(option.model_dump(mode="json"))
        if not options:
            raise TaskStateConflict("Task has no timed travel options to replan")

        context["plan_revision"] = revision
        context["replan"] = change.model_dump()
        title = task["title"]
        if change.delay_minutes and context.get("departure_time"):
            service_departure = datetime.fromisoformat(context["departure_time"]) + timedelta(minutes=change.delay_minutes)
            context["departure_time"] = service_departure.isoformat()
            if context.get("code"):
                title = f"{context['code']} 出行计划（{service_departure:%m-%d %H:%M}）"

        ts = now_iso()
        conn.execute(
            """UPDATE tasks SET status = 'waiting_approval', autonomy_level = 'ASK_APPROVAL',
               chosen_option_id = NULL, title = ?, context_json = ?, options_json = ?, updated_at = ? WHERE id = ?""",
            (title, json.dumps(context, ensure_ascii=False), json.dumps(options, ensure_ascii=False), ts, task_id),
        )
        conn.execute(
            "UPDATE scheduled_jobs SET status = 'cancelled' WHERE task_id = ? AND status = 'pending'",
            (task_id,),
        )
        # Retire pending actions belonging to the superseded plan before the next device sync.
        conn.execute(
            """UPDATE device_actions SET status = 'failed', result_json = ?, updated_at = ?
               WHERE task_id = ? AND status = 'pending' AND action_type IN ('SET_ALARM', 'SHOW_PLAN_NOTIFICATION')""",
            (json.dumps("superseded_by_replan"), ts, task_id),
        )
        action_id = new_id("act")
        payload = {"task_id": task_id, "title": title, "summary": summary, "options": options}
        conn.execute(
            """INSERT INTO device_actions
               (id, task_id, action_type, payload_json, status, created_at, updated_at)
               VALUES (?, ?, 'SHOW_PLAN_NOTIFICATION', ?, 'pending', ?, ?)""",
            (action_id, task_id, json.dumps(payload, ensure_ascii=False), ts, ts),
        )
    updated_task = store.get_task(task_id)
    action = store.get_device_action(action_id)
    await hub.broadcast_action(action)
    return {"task": updated_task, "dispatched_actions": [action]}
