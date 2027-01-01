from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.models import LOCAL_TIME
from app.skills.travel import _parse_departure_dt


def test_health_and_auth_guard(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    unauth = client.get("/api/v1/tasks")
    assert unauth.status_code == 401


def test_ticket_to_plan_choose_alarm_and_ws_flow(client: TestClient, auth_headers: dict[str, str]) -> None:
    with client.websocket_connect("/ws/device?token=test-secret-token") as ws:
        # 1. Simulate incoming 12306 ticket notification from Xiaomi phone
        resp = client.post(
            "/api/v1/events",
            headers=auth_headers,
            json={
                "type": "notification",
                "source": "com.MobileTicket",
                "title": "铁路12306出票通知",
                "text": "购票成功！G123次，2027年01月05日 14:30 由上海虹桥站开往北京南。",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["autonomy_level"] == "ASK_APPROVAL"
        assert body["status"] == "waiting_approval"
        task = body["task"]
        assert len(task["options"]) >= 2

        # WebSocket should immediately receive SHOW_PLAN_NOTIFICATION
        ws_msg = ws.receive_json()
        assert ws_msg["type"] == "device_action"
        assert ws_msg["action"]["action_type"] == "SHOW_PLAN_NOTIFICATION"
        notif_action_id = ws_msg["action"]["id"]

        ws.send_json({"type": "ack", "action_id": notif_action_id, "status": "acked"})

        # 2. User chooses option_a
        choose_resp = client.post(
            f"/api/v1/tasks/{task['id']}/choose",
            headers=auth_headers,
            json={"option_id": "option_a"},
        )
        assert choose_resp.status_code == 200
        chosen_data = choose_resp.json()
        assert chosen_data["task"]["status"] == "scheduled"
        assert chosen_data["task"]["chosen_option_id"] == "option_a"
        assert len(chosen_data["dispatched_actions"]) == 1
        alarm_action = chosen_data["dispatched_actions"][0]
        assert alarm_action["action_type"] == "SET_ALARM"
        assert len(chosen_data["scheduled_jobs"]) >= 1

        # WebSocket should receive SET_ALARM immediately
        ws_alarm = ws.receive_json()
        assert ws_alarm["type"] == "device_action"
        assert ws_alarm["action"]["action_type"] == "SET_ALARM"

        # 3. REST ack works as well
        ack_resp = client.post(
            f"/api/v1/device/actions/{alarm_action['id']}/ack",
            headers=auth_headers,
            json={"status": "acked", "result": "alarm_created"},
        )
        assert ack_resp.status_code == 200
        assert ack_resp.json()["status"] == "acked"
        assert ack_resp.json()["result"] == "alarm_created"


@pytest.mark.parametrize("status", ["scheduled", "cancelled", "completed"])
def test_choose_rejects_conflicting_status(
    client: TestClient, auth_headers: dict[str, str], status: str
) -> None:
    event = {"type": "notification", "source": "12306", "title": "车票", "text": "明天14:30 G123次"}
    if status == "completed":
        event = {"type": "chat", "source": "test", "title": "智能家居", "text": "请让超级小爱开灯"}
    created = client.post("/api/v1/events", headers=auth_headers, json=event)
    assert created.status_code == 200
    task_path = f"/api/v1/tasks/{created.json()['task_id']}"
    store = client.app.state.store
    request = {"option_id": "option_a"}

    if status == "cancelled":
        cancelled = client.post(f"{task_path}/cancel", headers=auth_headers)
        assert cancelled.status_code == 200
    else:
        chosen = client.post(f"{task_path}/choose", headers=auth_headers, json=request)
        assert chosen.status_code == 200

    task_before = client.get(task_path, headers=auth_headers).json()
    actions_before = store.list_device_actions()
    assert task_before["status"] == status
    conflict = client.post(f"{task_path}/choose", headers=auth_headers, json=request)
    assert conflict.status_code == 409
    assert status in conflict.json()["detail"]
    assert client.get(task_path, headers=auth_headers).json() == task_before
    assert store.list_device_actions() == actions_before


@pytest.mark.parametrize(
    ("text", "code", "station", "lead_minutes"),
    [
        ("CA1502 明早7点半 浦东机场", "CA1502", "浦东机场", 170),
        ("明早 07:30 出发机场：浦东机场", "行程班次", "浦东机场", 170),
        ("G123次明早0730由上海虹桥站出发", "G123", "上海虹桥站", 95),
    ],
)
def test_travel_event_uses_mode_specific_buffer(
    client: TestClient, auth_headers: dict[str, str], text: str, code: str, station: str, lead_minutes: int
) -> None:
    before = datetime.now(LOCAL_TIME)
    response = client.post(
        "/api/v1/events",
        headers=auth_headers,
        json={"type": "notification", "source": "短信", "title": "出票成功", "text": text},
    )
    after = datetime.now(LOCAL_TIME)
    assert response.status_code == 200
    task = response.json()["task"]
    assert task["context"]["code"] == code
    assert task["context"]["station"] == station
    departure = datetime.fromisoformat(task["context"]["departure_time"])
    assert departure.date() in {(instant + timedelta(days=1)).date() for instant in (before, after)}
    assert (departure.hour, departure.minute) == (7, 30)
    subway = next(option for option in task["options"] if option["id"] == "option_a")
    assert departure - datetime.fromisoformat(subway["departure_time"]) == timedelta(minutes=lead_minutes)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("明早", (2028, 1, 1, 8, 0)),
        ("今晚8：05", (2027, 12, 31, 20, 5)),
        ("今晚2030", (2027, 12, 31, 20, 30)),
        ("1月5日 上午9点15分", (2028, 1, 5, 9, 15)),
        ("01-05 0915", (2028, 1, 5, 9, 15)),
        ("2027年01月05日 14:30", (2027, 1, 5, 14, 30)),
        ("2月29日 08:10", (2028, 2, 29, 8, 10)),
    ],
)
def test_parse_travel_departure(text: str, expected: tuple[int, int, int, int, int]) -> None:
    now = datetime(2027, 12, 31, 10, tzinfo=LOCAL_TIME)
    assert _parse_departure_dt(text, now) == datetime(*expected, tzinfo=LOCAL_TIME)
