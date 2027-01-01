from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import Store
from app.models import LOCAL_TIME
from app.planner import choose_task_option
from app.scheduler import run_due_jobs_once
from app.ws import DeviceHub


@pytest.mark.asyncio
async def test_scheduler_fires_due_jobs_and_completes_task(tmp_path: Path) -> None:
    store = Store(tmp_path / "sched.db")
    store.init_db()

    evt = store.create_event("notification", "test", "票务", "测试出行")
    task = store.create_task(
        event_id=evt["id"],
        title="测试高铁行程",
        event_type="travel_ticket",
        status="scheduled",
        autonomy_level="ASK_APPROVAL",
        context={},
        options=[],
    )

    now = datetime(2027, 1, 2, 12, 0, tzinfo=LOCAL_TIME)
    due_time = (now - timedelta(minutes=1)).isoformat(timespec="seconds")
    future_time = (now + timedelta(hours=2)).isoformat(timespec="seconds")

    due_job = store.create_scheduled_job(
        task["id"],
        due_time,
        "pre_departure_check",
        {"title": "出发前复查", "message": "道路畅通", "urgency": "normal"},
    )
    future_job = store.create_scheduled_job(
        task["id"],
        future_time,
        "departure_reminder",
        {"title": "该出发了", "message": "准备出门", "urgency": "high"},
    )

    emitted = await run_due_jobs_once(store, now=now)
    assert len(emitted) == 1
    assert emitted[0]["action_type"] == "SHOW_REMINDER"
    assert emitted[0]["payload"]["title"] == "出发前复查"

    jobs_after = {j["id"]: j for j in store.list_scheduled_jobs(task_id=task["id"])}
    assert jobs_after[due_job["id"]]["status"] == "fired"
    assert jobs_after[future_job["id"]]["status"] == "pending"
    assert store.get_task(task["id"])["status"] == "scheduled"

    # Fire the remaining job
    emitted2 = await run_due_jobs_once(store, now=now + timedelta(hours=3))
    assert len(emitted2) == 1
    assert emitted2[0]["payload"]["urgency"] == "high"
    assert store.get_task(task["id"])["status"] == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize(("hour", "expected_eve"), [(20, True), (21, False), (22, False)])
async def test_choose_schedules_future_eve_reminder(tmp_path: Path, hour: int, expected_eve: bool) -> None:
    store = Store(tmp_path / "eve.db")
    store.init_db()
    event = store.create_event("notification", "test", "高铁票", "明早出发")
    now = datetime(2027, 1, 2, hour, tzinfo=LOCAL_TIME)
    departure = datetime(2027, 1, 3, 7, tzinfo=LOCAL_TIME)
    eve = datetime(2027, 1, 2, 21, tzinfo=LOCAL_TIME)
    task = store.create_task(
        event_id=event["id"],
        title="测试高铁",
        event_type="travel_ticket",
        status="waiting_approval",
        autonomy_level="ASK_APPROVAL",
        context={},
        options=[{"id": "a", "mode": "打车", "description": "出门", "departure_time": departure.isoformat()}],
    )

    chosen = await choose_task_option(task["id"], "a", store, DeviceHub(), now=now)
    jobs = {job["job_type"]: datetime.fromisoformat(job["run_at"]) for job in chosen["scheduled_jobs"]}
    expected = {
        "pre_departure_check": departure - timedelta(minutes=30),
        "departure_reminder": departure,
    }
    if expected_eve:
        expected["eve_reminder"] = eve
    assert jobs == expected
    if expected_eve:
        reminders = await run_due_jobs_once(store, now=eve)
        assert len(reminders) == 1
        assert reminders[0]["action_type"] == "SHOW_REMINDER"
        assert "证件" in reminders[0]["payload"]["message"]
        assert "天气" in reminders[0]["payload"]["message"]
        assert store.get_task(task["id"])["status"] == "scheduled"


def test_replan_replaces_options_and_cancels_pending_jobs(client: TestClient, auth_headers: dict[str, str]) -> None:
    date = datetime.now(LOCAL_TIME) + timedelta(days=3)
    with client.websocket_connect("/ws/device?token=test-secret-token") as ws:
        created = client.post(
            "/api/v1/events",
            headers=auth_headers,
            json={"type": "notification", "title": "高铁票", "text": f"G123次 {date:%Y-%m-%d} 14:30"},
        )
        assert created.status_code == 200
        task = created.json()["task"]
        task_path = f"/api/v1/tasks/{task['id']}"
        assert ws.receive_json()["action"]["action_type"] == "SHOW_PLAN_NOTIFICATION"
        old_option = task["options"][0]
        chosen = client.post(f"{task_path}/choose", headers=auth_headers, json={"option_id": old_option["id"]})
        assert chosen.status_code == 200
        assert ws.receive_json()["action"]["action_type"] == "SET_ALARM"
        old_jobs = {job["job_type"]: job["id"] for job in chosen.json()["scheduled_jobs"]}
        assert set(old_jobs) == {"eve_reminder", "pre_departure_check", "departure_reminder"}
        client.app.state.store.mark_job_fired(old_jobs["eve_reminder"])

        request = {"delay_minutes": 40, "traffic_delay_minutes": 15, "reason": "临时交通变化"}
        denied = client.post(f"{task_path}/replan", json=request)
        assert denied.status_code == 401
        replanned = client.post(f"{task_path}/replan", headers=auth_headers, json=request)
        assert replanned.status_code == 200
        response = replanned.json()
        revised = response["task"]
        assert revised["status"] == "waiting_approval"
        assert revised["chosen_option_id"] is None
        assert datetime.fromisoformat(revised["context"]["departure_time"]) == (
            datetime.fromisoformat(task["context"]["departure_time"]) + timedelta(minutes=40)
        )
        new_option = revised["options"][0]
        assert new_option["id"] != old_option["id"]
        assert datetime.fromisoformat(new_option["departure_time"]) == (
            datetime.fromisoformat(old_option["departure_time"]) + timedelta(minutes=25)
        )
        old_alarm = old_option["alarm_hour"] * 60 + old_option["alarm_minute"]
        assert new_option["alarm_hour"] * 60 + new_option["alarm_minute"] == (old_alarm + 25) % 1440
        notice = ws.receive_json()["action"]
        assert notice == response["dispatched_actions"][0]
        assert notice["action_type"] == "SHOW_PLAN_NOTIFICATION"
        assert notice["payload"]["options"] == revised["options"]
        assert notice["payload"]["title"] == revised["title"]
        assert "15:10" in revised["title"]
        assert "临时交通变化" in notice["payload"]["summary"]

        state = client.get(task_path, headers=auth_headers).json()
        assert {job["id"]: job["status"] for job in state["scheduled_jobs"]} == {
            old_jobs["eve_reminder"]: "fired",
            old_jobs["pre_departure_check"]: "cancelled",
            old_jobs["departure_reminder"]: "cancelled",
        }
        stale = client.post(f"{task_path}/choose", headers=auth_headers, json={"option_id": old_option["id"]})
        assert stale.status_code == 400
        approved = client.post(f"{task_path}/choose", headers=auth_headers, json={"option_id": new_option["id"]})
        assert approved.status_code == 200
        assert ws.receive_json()["action"]["action_type"] == "SET_ALARM"
        departure_job = next(job for job in approved.json()["scheduled_jobs"] if job["job_type"] == "departure_reminder")
        assert datetime.fromisoformat(departure_job["run_at"]) == datetime.fromisoformat(new_option["departure_time"])

        cancelled = client.post(f"{task_path}/cancel", headers=auth_headers)
        assert cancelled.status_code == 200
        conflict = client.post(f"{task_path}/replan", headers=auth_headers, json=request)
        assert conflict.status_code == 409
        assert "cancelled" in conflict.json()["detail"]
